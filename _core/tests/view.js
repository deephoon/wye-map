// 맵 화면의 스크립트를 브라우저 없이 돌려 봄. 사용: node view.js <맵.html>
// 모든 보기와 항목 주소를 하나씩 열어 오류가 나거나 화면이 비면 실패
const assert = require('node:assert');
const vm = require('node:vm');
const page = require('node:fs').readFileSync(process.argv[2], 'utf8');
const [, data] = page.match(/<script id="data"[^>]*>([\s\S]*?)<\/script>/);
const [, code] = page.match(/<script>([\s\S]*?)<\/script>/);

// 글만 담는 가짜 요소. 자리와 크기를 재는 선 그리기는 여기서 보지 않음
const element = () => ({
  innerHTML: '', textContent: '', value: '', dataset: {}, clientWidth: 1000, clientHeight: 600,
  style: { setProperty() {} }, classList: { toggle() {}, contains: () => false },
  setAttribute() {}, getAttribute: () => '0', addEventListener() {}, focus() {}, scrollIntoView() {}, closest: () => null,
  querySelector: () => null, querySelectorAll: () => [], getBoundingClientRect: () => ({ left: 0, top: 0, width: 0, height: 0 }),
  insertAdjacentHTML(_, html) { this.innerHTML += html; },
});
const nodes = {};
const document = { ...element(), documentElement: {}, body: element(), activeElement: null, createRange: () => ({ selectNode() {}, getClientRects: () => [] }),
  getElementById: id => (nodes[id] ??= Object.assign(element(), id === 'data' ? { textContent: data } : {})) };
// 옆 창의 이름을 제목에서 읽는 자리
document.getElementById('item').querySelector = () => element();
const world = vm.createContext({ document, location: { hash: '' }, history: { pushState() {}, replaceState() {} }, addEventListener() {}, scrollTo() {}, scrollBy() {},
  matchMedia: () => ({ matches: false }), requestAnimationFrame() {}, setTimeout, CSS: { escape: s => s }, innerWidth: 1440, scrollY: 0, console });
vm.runInContext(code, world);

const D = JSON.parse(data), ids = D.entities.map(e => e.id), problems = D.chains.map(c => c.problem.id), seen = {};
const open = hash => { world.location.hash = hash; vm.runInContext('show()', world); const html = nodes.view.innerHTML; assert(html.length > 60, `빈 화면: ${hash}`); assert(!html.includes('<img'), `막지 않은 글자: ${hash}`); assert(!/undefined|\[object/.test(html), `빠진 값: ${hash}`); return (seen[hash] = html); };
for (const view of ['ask', 'differ', 'map']) for (const id of ['', ...ids]) open(`#/${view}/${id}`);
for (const p of problems) for (const id of ['', ...ids, 'gap-kpi', 'gap-judgment', 'constructor']) open(`#/problem/${p}/${id}`);

const lost = D.entities.find(e => e.evidence.some(x => !x.found));
if (lost) assert(!open(`#/map/${lost.id}`).match(/<mark>/), '원문에 없는 인용을 밝힘');
// 물어볼 것의 글에 질문이 온전히 들어 있는지. 제목에 줄표가 있어도 잘리지 않아야 함
const text = vm.runInContext('groups.flatMap(g => g.list.map(askText)).join("\\n")', world);
for (const q of D.asks) assert(text.includes(q.body || q.question) && text.includes(q.kind === 'gap' ? q.about : ''), `질문이 잘림: ${q.question}`);
console.log(`보기 ${Object.keys(seen).length}개 확인`);
