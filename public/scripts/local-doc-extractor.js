(function () {
  'use strict';

  var LIMITS = {
    MAX_FILE_SIZE_BYTES: 2 * 1024 * 1024, // 2 MB per file
    MAX_FILES_PER_BATCH: 10,
    MAX_TOTAL_BATCH_BYTES: 8 * 1024 * 1024, // 8 MB per batch
    MAX_PDF_PAGES: 25,
    MAX_EXTRACTED_CHARS: 150000,
    MAX_DOCX_XML_BYTES: 10 * 1024 * 1024, // 10 MB uncompressed XML cap
    ALLOWED_EXTENSIONS: ['pdf', 'docx', 'txt', 'md', 'csv', 'json', 'log'],
  };

  var pdfjsPromise = null;

  function formatBytes(bytes) {
    if (bytes < 1024) return bytes + ' B';
    if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(1) + ' KB';
    return (bytes / (1024 * 1024)).toFixed(2) + ' MB';
  }

  function getExtension(filename) {
    var name = String(filename || '').trim();
    var idx = name.lastIndexOf('.');
    if (idx <= 0 || idx === name.length - 1) return '';
    return name.slice(idx + 1).toLowerCase();
  }

  function stripExtension(filename) {
    return String(filename || 'document').replace(/\.[^.]+$/, '') || 'document';
  }

  async function loadPdfJs() {
    if (!pdfjsPromise) {
      pdfjsPromise = import('/vendor/pdfjs/pdf.min.mjs').then(function (lib) {
        if (lib && lib.GlobalWorkerOptions) {
          lib.GlobalWorkerOptions.workerSrc = '/vendor/pdfjs/pdf.worker.min.mjs';
        }
        return lib;
      });
    }
    return pdfjsPromise;
  }

  async function extractPdfText(file, warnings) {
    var pdfjsLib = await loadPdfJs();
    var buffer = await file.arrayBuffer();
    var loadingTask = pdfjsLib.getDocument({ data: new Uint8Array(buffer) });
    var pdf = await loadingTask.promise;

    try {
      var totalPages = pdf.numPages || 0;
      var pagesToRead = Math.min(totalPages, LIMITS.MAX_PDF_PAGES);
      var pageTexts = [];

      for (var pageNum = 1; pageNum <= pagesToRead; pageNum++) {
        var page = await pdf.getPage(pageNum);
        var content = await page.getTextContent();
        var items = Array.isArray(content && content.items) ? content.items : [];
        var lines = [];
        var currentLine = '';

        for (var i = 0; i < items.length; i++) {
          var item = items[i];
          var str = typeof item.str === 'string' ? item.str : '';
          if (str) {
            if (currentLine && !currentLine.endsWith(' ') && !str.startsWith(' ')) {
              currentLine += ' ';
            }
            currentLine += str;
          }
          if (item && item.hasEOL) {
            if (currentLine.trim()) lines.push(currentLine.trim());
            currentLine = '';
          }
        }
        if (currentLine.trim()) {
          lines.push(currentLine.trim());
        }
        if (lines.length > 0) {
          pageTexts.push(lines.join('\n'));
        }
      }

      if (totalPages > LIMITS.MAX_PDF_PAGES) {
        warnings.push(
          file.name +
            ': extracted first ' +
            LIMITS.MAX_PDF_PAGES +
            ' of ' +
            totalPages +
            ' pages (25-page browser limit).'
        );
      }

      var combined = pageTexts.join('\n\n').trim();
      if (combined.length < 20) {
        warnings.push(
          file.name +
            ': very little selectable text found (<20 chars). If this is a scanned image PDF, please copy/paste text or run OCR first.'
        );
      }
      return combined;
    } finally {
      if (pdf && typeof pdf.destroy === 'function') {
        try {
          await pdf.destroy();
        } catch (e) {
          // Ignore cleanup errors
        }
      }
    }
  }

  async function inflateRawWithCap(compressedBytes, maxBytes) {
    if (typeof DecompressionStream === 'undefined') {
      throw new Error('This browser does not support DecompressionStream for .docx files.');
    }
    var ds = new DecompressionStream('deflate-raw');
    var stream = new Blob([compressedBytes]).stream().pipeThrough(ds);
    var reader = stream.getReader();
    var chunks = [];
    var total = 0;

    while (true) {
      var res = await reader.read();
      if (res.done) break;
      var val = res.value;
      total += val.byteLength;
      if (total > maxBytes) {
        try {
          await reader.cancel();
        } catch (e) {
          // Ignore cancel error
        }
        throw new Error('Decompressed .docx XML exceeds the 10 MB safety limit.');
      }
      chunks.push(val);
    }

    var merged = new Uint8Array(total);
    var offset = 0;
    for (var i = 0; i < chunks.length; i++) {
      merged.set(chunks[i], offset);
      offset += chunks[i].byteLength;
    }
    return new TextDecoder('utf-8').decode(merged);
  }

  function parseDocxXml(xmlString) {
    var parser = new DOMParser();
    var doc = parser.parseFromString(xmlString, 'application/xml');
    if (doc.getElementsByTagName('parsererror').length > 0) {
      throw new Error('Invalid XML inside .docx document.');
    }

    var paragraphs = doc.getElementsByTagNameNS('*', 'p');
    if (!paragraphs || paragraphs.length === 0) {
      paragraphs = doc.getElementsByTagName('w:p');
    }

    var outLines = [];
    for (var i = 0; i < paragraphs.length; i++) {
      var p = paragraphs[i];
      var textParts = [];
      var walk = function (node) {
        if (!node) return;
        var local = node.localName || node.nodeName || '';
        if (local === 't' || local === 'w:t') {
          textParts.push(node.textContent || '');
          return;
        }
        if (local === 'tab' || local === 'w:tab') {
          textParts.push('\t');
          return;
        }
        if (local === 'br' || local === 'w:br') {
          textParts.push('\n');
          return;
        }
        var children = node.childNodes;
        if (children) {
          for (var c = 0; c < children.length; c++) {
            walk(children[c]);
          }
        }
      };
      walk(p);
      var line = textParts.join('').replace(/\u00a0/g, ' ').trim();
      if (line) {
        outLines.push(line);
      }
    }

    return outLines.join('\n').trim();
  }

  async function extractDocxText(file) {
    var buf = await file.arrayBuffer();
    var bytes = new Uint8Array(buf);
    var view = new DataView(buf);
    var minLen = 22;
    if (bytes.length < minLen) {
      throw new Error(file.name + ' is not a valid .docx archive.');
    }

    // Locate End of Central Directory (0x06054b50)
    var searchStart = Math.max(0, bytes.length - 65558);
    var eocdPos = -1;
    for (var pos = bytes.length - minLen; pos >= searchStart; pos--) {
      if (view.getUint32(pos, true) === 0x06054b50) {
        eocdPos = pos;
        break;
      }
    }
    if (eocdPos === -1) {
      throw new Error(file.name + ' is missing ZIP directory metadata.');
    }

    var totalEntries = view.getUint16(eocdPos + 10, true);
    var cdOffset = view.getUint32(eocdPos + 16, true);
    var decoder = new TextDecoder('utf-8');

    var cursor = cdOffset;
    var targetEntry = null;
    for (var idx = 0; idx < totalEntries && cursor + 46 <= bytes.length; idx++) {
      if (view.getUint32(cursor, true) !== 0x02014b50) break;
      var method = view.getUint16(cursor + 10, true);
      var compSize = view.getUint32(cursor + 20, true);
      var uncompSize = view.getUint32(cursor + 24, true);
      var nameLen = view.getUint16(cursor + 28, true);
      var extraLen = view.getUint16(cursor + 30, true);
      var commentLen = view.getUint16(cursor + 32, true);
      var localOffset = view.getUint32(cursor + 42, true);

      var entryName = decoder.decode(bytes.subarray(cursor + 46, cursor + 46 + nameLen));
      if (entryName === 'word/document.xml') {
        targetEntry = {
          method: method,
          compSize: compSize,
          uncompSize: uncompSize,
          localOffset: localOffset,
        };
        break;
      }
      cursor += 46 + nameLen + extraLen + commentLen;
    }

    if (!targetEntry) {
      throw new Error(file.name + ' does not contain word/document.xml.');
    }
    if (targetEntry.uncompSize > LIMITS.MAX_DOCX_XML_BYTES) {
      throw new Error(file.name + ': word/document.xml exceeds the 10 MB safety limit.');
    }
    if (targetEntry.localOffset + 30 > bytes.length || view.getUint32(targetEntry.localOffset, true) !== 0x04034b50) {
      throw new Error(file.name + ': invalid local file header.');
    }

    var localNameLen = view.getUint16(targetEntry.localOffset + 26, true);
    var localExtraLen = view.getUint16(targetEntry.localOffset + 28, true);
    var dataStart = targetEntry.localOffset + 30 + localNameLen + localExtraLen;
    var dataEnd = dataStart + targetEntry.compSize;
    if (dataEnd > bytes.length) {
      throw new Error(file.name + ': truncated .docx entry.');
    }

    var slice = bytes.subarray(dataStart, dataEnd);
    var xmlText = '';
    if (targetEntry.method === 0) {
      if (slice.byteLength > LIMITS.MAX_DOCX_XML_BYTES) {
        throw new Error(file.name + ': stored XML exceeds 10 MB limit.');
      }
      xmlText = decoder.decode(slice);
    } else if (targetEntry.method === 8) {
      xmlText = await inflateRawWithCap(slice, LIMITS.MAX_DOCX_XML_BYTES);
    } else {
      throw new Error(file.name + ': unsupported ZIP compression method (' + targetEntry.method + ').');
    }

    return parseDocxXml(xmlText);
  }

  async function extractFiles(fileList, options) {
    var opts = options || {};
    var requestedMax = Number(opts.maxFiles) || LIMITS.MAX_FILES_PER_BATCH;
    var effectiveMaxFiles = Math.min(Math.max(1, requestedMax), LIMITS.MAX_FILES_PER_BATCH);

    var allowedExts = Array.isArray(opts.allowedExtensions) && opts.allowedExtensions.length > 0
      ? opts.allowedExtensions.map(function (e) { return String(e).toLowerCase().replace(/^\./, ''); })
      : LIMITS.ALLOWED_EXTENSIONS;

    var rawFiles = Array.isArray(fileList) ? fileList : Array.from(fileList || []);
    var documents = [];
    var errors = [];
    var warnings = [];

    if (rawFiles.length > effectiveMaxFiles) {
      warnings.push(
        'Selected ' +
          rawFiles.length +
          ' files; only the first ' +
          effectiveMaxFiles +
          ' file(s) were processed (batch limit).'
      );
    }

    var filesToProcess = rawFiles.slice(0, effectiveMaxFiles);
    var runningBytes = 0;

    for (var i = 0; i < filesToProcess.length; i++) {
      var file = filesToProcess[i];
      var ext = getExtension(file.name);

      if (!ext || allowedExts.indexOf(ext) === -1) {
        errors.push(
          file.name +
            ': unsupported file format (.' +
            (ext || 'unknown') +
            '). Allowed: ' +
            allowedExts.map(function (x) { return '.' + x; }).join(', ') +
            '.'
        );
        continue;
      }

      if (file.size <= 0) {
        errors.push(file.name + ': file is empty (0 bytes).');
        continue;
      }

      if (file.size > LIMITS.MAX_FILE_SIZE_BYTES) {
        errors.push(
          file.name +
            ' (' +
            formatBytes(file.size) +
            ') exceeds the 2 MB per-file safety limit.'
        );
        continue;
      }

      if (runningBytes + file.size > LIMITS.MAX_TOTAL_BATCH_BYTES) {
        errors.push(
          file.name +
            ' skipped: total batch upload exceeds the 8 MB safety limit.'
        );
        continue;
      }

      runningBytes += file.size;

      try {
        var text = '';
        if (ext === 'pdf') {
          text = await extractPdfText(file, warnings);
        } else if (ext === 'docx') {
          text = await extractDocxText(file);
        } else {
          text = await file.text();
        }

        text = String(text || '').replace(/\r\n/g, '\n').trim();
        if (text.length > LIMITS.MAX_EXTRACTED_CHARS) {
          text = text.slice(0, LIMITS.MAX_EXTRACTED_CHARS);
          warnings.push(
            file.name + ': text truncated to 150,000 characters (browser memory safety cap).'
          );
        }

        if (!text) {
          warnings.push(file.name + ': no readable text was extracted.');
          continue;
        }

        documents.push({
          name: file.name,
          label: stripExtension(file.name),
          text: text,
          size: file.size,
        });
      } catch (err) {
        errors.push(
          file.name + ': ' + (err && err.message ? err.message : 'failed to extract text locally.')
        );
      }
    }

    return {
      documents: documents,
      errors: errors,
      warnings: warnings,
    };
  }

  function renderStatus(el, result, loadingMsg) {
    if (!el) return;
    var baseClass = 'rounded-lg border px-3 py-2 text-xs leading-relaxed ';

    if (loadingMsg) {
      el.className = baseClass + 'border-[#38bdf8]/40 bg-[#38bdf8]/10 text-[#38bdf8]';
      el.textContent = loadingMsg;
      return;
    }

    if (!result) {
      el.className = 'hidden';
      el.textContent = '';
      return;
    }

    var docs = result.documents || [];
    var errors = result.errors || [];
    var warnings = result.warnings || [];

    if (docs.length === 0 && errors.length === 0 && warnings.length === 0) {
      el.className = 'hidden';
      el.textContent = '';
      return;
    }

    var parts = [];
    if (docs.length > 0) {
      parts.push(
        'Loaded ' +
          docs.length +
          ' file(s) locally in browser RAM (0 bytes uploaded): ' +
          docs.map(function (d) { return d.name; }).join(', ') +
          '.'
      );
    }
    if (warnings.length > 0) {
      parts.push('Notice: ' + warnings.join(' | '));
    }
    if (errors.length > 0) {
      parts.push('Rejected: ' + errors.join(' | '));
    }

    if (docs.length === 0 && errors.length > 0) {
      el.className = baseClass + 'border-[#ef4444]/40 bg-[#ef4444]/10 text-[#fca5a5]';
    } else if (errors.length > 0 || warnings.length > 0) {
      el.className = baseClass + 'border-[#f59e0b]/40 bg-[#f59e0b]/10 text-[#fde68a]';
    } else {
      el.className = baseClass + 'border-[#10b981]/40 bg-[#10b981]/10 text-[#6ee7b7]';
    }

    el.textContent = parts.join(' ');
  }

  function bindDropzone(dropzoneEl, fileInputEl, onFilesSelected) {
    if (!dropzoneEl || !fileInputEl) return;

    var activeClasses = ['border-[#38bdf8]', 'bg-[#38bdf8]/10'];
    function setHighlight(on) {
      for (var i = 0; i < activeClasses.length; i++) {
        if (on) {
          dropzoneEl.classList.add(activeClasses[i]);
        } else {
          dropzoneEl.classList.remove(activeClasses[i]);
        }
      }
    }

    ['dragenter', 'dragover'].forEach(function (evName) {
      dropzoneEl.addEventListener(evName, function (evt) {
        evt.preventDefault();
        evt.stopPropagation();
        setHighlight(true);
      });
    });

    ['dragleave', 'dragend'].forEach(function (evName) {
      dropzoneEl.addEventListener(evName, function (evt) {
        evt.preventDefault();
        evt.stopPropagation();
        setHighlight(false);
      });
    });

    dropzoneEl.addEventListener('drop', function (evt) {
      evt.preventDefault();
      evt.stopPropagation();
      setHighlight(false);
      var dt = evt.dataTransfer;
      var files = dt && dt.files ? Array.from(dt.files) : [];
      if (files.length > 0 && typeof onFilesSelected === 'function') {
        onFilesSelected(files);
      }
    });

    dropzoneEl.addEventListener('click', function (evt) {
      if (evt.target === fileInputEl) return;
      if (dropzoneEl.tagName === 'LABEL') return;
      if (evt.target && typeof evt.target.closest === 'function' && evt.target.closest('label')) return;
      fileInputEl.click();
    });

    dropzoneEl.addEventListener('keydown', function (evt) {
      if (evt.key === 'Enter' || evt.key === ' ') {
        evt.preventDefault();
        fileInputEl.click();
      }
    });
  }

  window.ZeroCloudDocExtractor = {
    LIMITS: LIMITS,
    extractFiles: extractFiles,
    renderStatus: renderStatus,
    bindDropzone: bindDropzone,
  };
})();
