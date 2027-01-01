import fs from 'node:fs';
import path from 'node:path';

const targetArg = process.argv[2];
const rootDir = path.resolve(process.cwd(), 'src');

function collectTsx(dir) {
  const out = [];
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) {
      out.push(...collectTsx(full));
    } else if (entry.isFile() && entry.name.endsWith('.tsx')) {
      out.push(full);
    }
  }
  return out;
}

const files = targetArg
  ? [path.resolve(process.cwd(), targetArg)]
  : [
      ...collectTsx(path.join(rootDir, 'components')),
      ...collectTsx(path.join(rootDir, 'pages')),
    ];

let failures = 0;

for (const file of files) {
  const baseName = path.basename(file, '.tsx');
  const content = fs.readFileSync(file, 'utf8');
  const errors = [];

  if (!new RegExp(`interface\\s+${baseName}Props\\b`).test(content)) {
    errors.push(`缺少必要介面：${baseName}Props`);
  }
  if (/href=["']#["']/.test(content)) {
    errors.push('偵測到未轉換的佔位連結 href="#"');
  }
  if (/Copyright\s+\d{4}\s+Google/.test(content)) {
    errors.push('不可包含 Google 授權檔頭');
  }
  if (/#[0-9a-fA-F]{6}\b/.test(content)) {
    errors.push('元件內禁止硬編碼 Hex 色碼，請改用語意化 Tailwind Token');
  }

  if (errors.length > 0) {
    failures += 1;
    console.error(`[FAIL] ${path.relative(process.cwd(), file)}: ${errors.join('；')}`);
  } else {
    console.log(`[OK] ${path.relative(process.cwd(), file)}`);
  }
}

process.exit(failures > 0 ? 1 : 0);
