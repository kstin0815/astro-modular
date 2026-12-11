// 首頁等內容裡可以寫這幾個記號，建置時換成數字：
//   {{文章數}}  posts 的篇數（不含草稿）
//   {{貼文數}}  docs（臉書貼文備份）的篇數（不含草稿）
//   {{瀏覽數}}  全站瀏覽次數，訪客打開頁面時才即時載入
import { visit } from 'unist-util-visit';
import { readdirSync, readFileSync, statSync } from 'node:fs';
import { join } from 'node:path';

const TOKEN = /\{\{(文章數|貼文數|瀏覽數)\}\}/g;

function countEntries(dir: string): number {
  let n = 0;
  const walk = (d: string) => {
    let names: string[] = [];
    try { names = readdirSync(d); } catch { return; }
    for (const name of names) {
      if (name.startsWith('.') || name === 'attachments') continue;
      const full = join(d, name);
      if (statSync(full).isDirectory()) walk(full);
      else if (/\.mdx?$/.test(name)) {
        const head = readFileSync(full, 'utf-8').slice(0, 2000);
        const fm = head.match(/^---\r?\n([\s\S]*?)\r?\n---/);
        if (!(fm && /^draft:\s*true\s*$/m.test(fm[1]))) n++;
      }
    }
  };
  walk(dir);
  return n;
}

export default function remarkSiteCounts() {
  return (tree: any) => {
    let counts: Record<string, string> | null = null;
    const getCounts = () => {
      if (!counts) {
        const root = join(process.cwd(), 'src', 'content');
        const fmt = new Intl.NumberFormat('zh-TW');
        counts = {
          文章數: fmt.format(countEntries(join(root, 'posts'))),
          貼文數: fmt.format(countEntries(join(root, 'docs'))),
        };
      }
      return counts;
    };
    visit(tree, 'text', (node: any, index: number | undefined, parent: any) => {
      if (!parent || index === undefined || !TOKEN.test(node.value)) return;
      TOKEN.lastIndex = 0;
      const parts: any[] = [];
      let last = 0;
      for (const m of node.value.matchAll(TOKEN)) {
        if (m.index! > last) parts.push({ type: 'text', value: node.value.slice(last, m.index) });
        if (m[1] === '瀏覽數') {
          parts.push({ type: 'html', value: '<span data-views-total style="font-variant-numeric: tabular-nums">…</span>' });
        } else {
          parts.push({ type: 'text', value: getCounts()[m[1]] });
        }
        last = m.index! + m[0].length;
      }
      if (last < node.value.length) parts.push({ type: 'text', value: node.value.slice(last) });
      parent.children.splice(index, 1, ...parts);
      return index + parts.length;
    });
  };
}
