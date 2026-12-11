// docs 分類資料夾 → 網址用的英文名稱
// 資料夾和 frontmatter 的 category 維持中文，只有網址換成英文。
// 新增分類資料夾時，在這裡加一行；沒有對照的資料夾會照原名出現在網址裡。
export const DOC_CATEGORY_SLUGS: Record<string, string> = {
  生活: "life",
  表達: "rhetoric",
  觀點: "opinion",
  辯論: "debate",
  閱讀: "reading",
};

// 把 docs 底下的相對路徑（例如「生活/170330.md」或「生活/170330」）轉成網址用的 id（life/170330）
export function docIdFromPath(relPath: string): string {
  const clean = relPath.replace(/\\/g, "/").replace(/\.mdx?$/, "").replace(/\/index$/, "");
  const parts = clean.split("/");
  if (parts.length > 1 && DOC_CATEGORY_SLUGS[parts[0]]) {
    parts[0] = DOC_CATEGORY_SLUGS[parts[0]];
  }
  return parts.join("/");
}
