import fs from 'node:fs';
import path from 'node:path';

const root = process.cwd();
const srcDir = path.join(root, 'node_modules', 'pdfjs-dist', 'build');
const outDir = path.join(root, 'public', 'vendor', 'pdfjs');

const files = ['pdf.min.mjs', 'pdf.worker.min.mjs'];

for (const file of files) {
  const srcPath = path.join(srcDir, file);
  if (!fs.existsSync(srcPath)) {
    console.error(`[copy_pdfjs] Missing required file: ${srcPath}. Run 'npm install' first.`);
    process.exit(1);
  }
}

fs.mkdirSync(outDir, { recursive: true });
for (const file of files) {
  fs.copyFileSync(path.join(srcDir, file), path.join(outDir, file));
}

console.log(`[copy_pdfjs] Copied ${files.join(', ')} -> ${outDir}`);
