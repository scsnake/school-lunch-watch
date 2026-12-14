import './style.css';
import type {
  Meta, SchoolIdx, CompanyIdx, School, Company, Role, SourceStatus, Hygiene,
  DemeritLatest, TaipeiDemeritsDataset,
} from './types';

/* ---------- helpers ---------- */
const app = document.getElementById('app') as HTMLElement;

const esc = (s: unknown): string =>
  String(s ?? '').replace(/[&<>"']/g, (c) =>
    ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c] as string));

const safeUrl = (u: string | null | undefined): string => (u && /^https?:\/\//i.test(u) ? u : '');
const ext = (u: string | null | undefined, text: string): string => {
  const url = safeUrl(u);
  return url ? `<a href="${esc(url)}" target="_blank" rel="noopener noreferrer">${esc(text)} ↗</a>` : '';
};
const pct = (v: number | null | undefined): string => (v == null ? '—' : `${Math.round(v * 100)}%`);
const num = (n: number): string => (Math.round(n * 10) / 10).toString();
const trimAddr = (s: string | null | undefined): string => (s ?? '').trim();

const ROLE_LABEL: Record<Role, string> = {
  caterer: '團膳廠商',
  supplier: '食材供應商',
  school_kitchen: '校內廚房',
};
const STATUS_LABEL: Record<SourceStatus, string> = { ok: '正常', partial: '部分可用', unavailable: '無法取得' };
const MATCH_LABEL: Record<string, string> = {
  name_exact: '名稱完全比對（非統編）',
  name_base: '公司主體名稱比對（去公司型態／駐校尾碼）',
  ubn: '統一編號比對',
  fda_id: '食藥署登錄字號比對',
  name_address: '名稱＋地址比對',
  name_fuzzy: '名稱近似比對（非統編）',
};
const KIND_LABEL: Record<string, string> = {
  tfda_nonconforming: '食藥署：不符合規定食品',
  taipei_demerit: '臺北市午餐團膳記點',
  demerit: '學校午餐扣點／缺失',
  inspection: '衛生稽查／抽驗',
  taipei_sampling_fail: '臺北市食品抽驗不合格',
  sampling: '食品抽驗',
};
const SHARED_LABEL: Record<string, string> = { address: '相同登記地址', representative: '相同負責人' };

function scoreClass(s: number | null | undefined): string {
  if (s == null) return 'na';
  if (s >= 80) return 'good';
  if (s >= 60) return 'mid';
  return 'bad';
}
const scorePill = (s: number | null | undefined): string =>
  s == null ? '<span class="pill na">—</span>' : `<span class="pill ${scoreClass(s)}">${s} 分</span>`;

const roleBadges = (roles: Role[]): string =>
  roles.map((r) => `<span class="badge role-${r}">${ROLE_LABEL[r] ?? esc(r)}</span>`).join('');

const haccpBadge = (h: boolean | null | undefined): string =>
  h ? '<span class="badge ok">HACCP</span>' : '<span class="badge off">未填報 HACCP</span>';
const fdaBadge = (id: string | null | undefined): string =>
  id ? '<span class="badge ok">食藥署登錄</span>' : '<span class="badge off">無食藥署登錄</span>';
const modeBadge = (m: string): string => `<span class="badge mode-${esc(m)}">${esc(m === '未知' ? '尚未取得供餐資料' : m)}</span>`;
const newsBadge = (n: number | null | undefined, jump?: { href?: string; targetId?: string }): string => {
  if (!n || n <= 0) return '';
  if (jump?.targetId) {
    return `<button type="button" class="badge news news-jump" data-jump="${esc(jump.targetId)}" title="點擊跳至近期相關新聞">📰 ${n} 則相關新聞 ↓</button>`;
  }
  if (jump?.href) {
    return `<a class="badge news news-jump" href="${jump.href}" title="點擊查看近期相關新聞">📰 ${n} 則相關新聞 →</a>`;
  }
  return `<span class="badge news" title="Google News 近一年食安／團膳相關新聞">📰 ${n} 則相關新聞</span>`;
};

const demeritBadge = (d: DemeritLatest | null | undefined, jump?: { href?: string; targetId?: string }): string => {
  if (!d) return '';
  const minor = d.minor_avg.toFixed(1);
  const major = d.major_avg.toFixed(1);
  let cls = 'demerit-zero';
  let text = `✅ 北市${d.short_label} 零記點`;
  if (d.major_avg > 0) {
    cls = 'demerit-major';
    text = `🚨 北市${d.short_label} 小${minor}／大${major}`;
  } else if (d.minor_avg >= 1.0) {
    cls = 'demerit-high';
    text = `⚠️ 北市${d.short_label} 小點 ${minor}`;
  } else if (d.minor_avg > 0) {
    cls = 'demerit-low';
    text = `📋 北市${d.short_label} 小點 ${minor}`;
  }
  const tip = `${d.label}（臺北市供餐 ${d.taipei_schools} 校）：平均每校記小點 ${minor}、記大點 ${major}`;
  if (jump?.targetId) {
    return `<button type="button" class="badge ${cls} demerit-jump" data-jump="${esc(jump.targetId)}" title="${esc(tip)}">${esc(text)} ↓</button>`;
  }
  if (jump?.href) {
    return `<a class="badge ${cls} demerit-jump" href="${jump.href}" title="${esc(tip)}">${esc(text)} →</a>`;
  }
  return `<span class="badge ${cls}" title="${esc(tip)}">${esc(text)}</span>`;
};

const levelBadge = (lv: string | null | undefined): string =>
  lv ? `<span class="badge plain">${esc(lv)}</span>` : '';

const isLoginSource = (s: { id?: string; requires_login?: boolean }): boolean =>
  Boolean(s.requires_login || s.id === 'eatingright');
const LOGIN_BADGE = '<span class="badge auth-req" title="原始網站須以臺北市校園單一簽入（ldap.tp.edu.tw）登入，由維護者於本機擷取快照">🔐 需登入（手動快照）</span>';

const cityBadge = (city: string, district: string): string =>
  `<span class="badge city">${esc(city)}${district ? '・' + esc(district) : ''}</span>`;

/** Strip "新北市樹林區" prefix for compact school display. */
const shortSchool = (name: string, city: string, district: string): string =>
  name.startsWith(city + district) ? name.slice((city + district).length) : name;

/* ---------- data ---------- */
const cache = new Map<string, Promise<unknown>>();
function getJSON<T>(path: string): Promise<T> {
  let p = cache.get(path);
  if (!p) {
    p = fetch(`./data/${path}`).then((r) => {
      if (!r.ok) throw new Error(`${path}: HTTP ${r.status}`);
      return r.json();
    });
    p.catch(() => cache.delete(path));
    cache.set(path, p);
  }
  return p as Promise<T>;
}
const loadIndex = () =>
  Promise.all([getJSON<Meta>('meta.json'), getJSON<SchoolIdx[]>('schools.json'), getJSON<CompanyIdx[]>('companies.json')]);

/* ---------- shell ---------- */
function shell(meta: Meta | null, active: string, body: string): string {
  const nav = (href: string, label: string, id: string) =>
    `<a href="${href}" class="${active === id ? 'active' : ''}">${label}</a>`;
  const footer = meta
    ? `<p>資料產生時間：${esc(new Date(meta.generated_at).toLocaleString('zh-TW', { hour12: false }))}　｜　資料期間：${esc(meta.period_start)} ～ ${esc(meta.period_end)}（共 ${meta.days} 日）</p>`
    : '';
  return `
  <header class="topbar"><div class="wrap bar">
    <a class="brand" href="#/">🍱 雙北校園營養午餐透明網</a>
    <nav>${nav('#/', '首頁查詢', 'home')}${nav('#/?tab=companies&reset=1', '廠商總覽', 'companies')}${nav('#/taipei-demerits', '臺北市記點排行', 'demerits')}${nav('#/about', '資料來源與計分說明', 'about')}</nav>
  </div></header>
  <main class="wrap">${body}</main>
  <footer class="footer"><div class="wrap">
    ${footer}
    <p>本站資料彙整自政府公開紀錄（教育部午餐食材登錄平臺、經濟部商工登記、政府電子採購網、食藥署等）及標示「🔐 需登入（手動快照）」之登入限定來源（臺北市午餐記點查詢），僅供參考，不構成對任何廠商的法律認定或建議；評分為依上述資料機械計算，缺漏的來源不代表廠商無違規。</p>
  </div></footer>`;
}

const loading = (): string => '<div class="state">載入中…</div>';
const errorBox = (msg: string): string =>
  `<div class="state error"><p>資料載入失敗：${esc(msg)}</p><p><a href="#/">回首頁</a></p></div>`;

function render(html: string): void {
  app.innerHTML = html;
}

/* ---------- routing ---------- */
interface Route { name: 'home' | 'school' | 'company' | 'demerits' | 'about' | 'notfound'; param?: string; query: URLSearchParams }

function parseRoute(): Route {
  const raw = location.hash.replace(/^#/, '') || '/';
  const [path, qs = ''] = raw.split('?');
  const query = new URLSearchParams(qs);
  const parts = path.split('/').filter(Boolean);
  if (parts.length === 0) return { name: 'home', query };
  if (parts[0] === 'school' && parts[1]) return { name: 'school', param: decodeURIComponent(parts[1]), query };
  if (parts[0] === 'company' && parts[1]) return { name: 'company', param: decodeURIComponent(parts[1]), query };
  if (parts[0] === 'taipei-demerits') return { name: 'demerits', query };
  if (parts[0] === 'about') return { name: 'about', query };
  return { name: 'notfound', query };
}

let navToken = 0;
async function route(): Promise<void> {
  const token = ++navToken;
  const r = parseRoute();
  const keepScroll = r.name === 'home' && homeMounted;
  render(shell(null, r.name === 'home' && r.query.get('tab') === 'companies' ? 'companies' : r.name, loading()));
  try {
    const meta = await getJSON<Meta>('meta.json');
    let active: string = r.name;
    let body = '';
    let after: (() => void) | null = null;
    if (r.name === 'home') {
      const [, schools, companies] = await loadIndex();
      if (token !== navToken) return;
      const h = home(meta, schools, companies, r.query);
      body = h.html; after = h.mount;
      active = r.query.get('tab') === 'companies' ? 'companies' : 'home';
    } else if (r.name === 'school') {
      const s = await getJSON<School>(`schools/${encodeURIComponent(r.param!)}.json`).catch(() => null);
      if (token !== navToken) return;
      body = s ? schoolView(s, meta) : notFound('找不到這所學校的供餐資料（可能尚未納入本次資料範圍）。');
      if (s) after = () => mountSchool(s);
    } else if (r.name === 'company') {
      const c = await getJSON<Company>(`companies/${encodeURIComponent(r.param!)}.json`).catch(() => null);
      if (token !== navToken) return;
      body = c ? companyView(c, meta) : notFound('找不到這間廠商的資料。');
      if (c) after = () => mountCompany(c, r.query.get('section'));
    } else if (r.name === 'demerits') {
      const dem = await getJSON<TaipeiDemeritsDataset>('taipei_demerits.json').catch(() => null);
      if (token !== navToken) return;
      if (dem) {
        body = taipeiDemeritsView(dem, meta);
        after = () => mountTaipeiDemerits(dem);
      } else {
        body = notFound('尚未產生臺北市午餐記點快照資料。');
      }
    } else if (r.name === 'about') {
      body = aboutView(meta);
    } else {
      body = notFound('找不到這個頁面。');
    }
    if (token !== navToken) return;
    render(shell(meta, active, body));
    homeMounted = r.name === 'home';
    after?.();
    document.title = pageTitle(r) + '｜雙北校園營養午餐透明網';
    if (!keepScroll) window.scrollTo(0, 0);
  } catch (e) {
    if (token !== navToken) return;
    render(shell(null, r.name, errorBox(e instanceof Error ? e.message : String(e))));
  }
}
let homeMounted = false;

function pageTitle(r: Route): string {
  switch (r.name) {
    case 'home': return r.query.get('tab') === 'companies' ? '廠商總覽' : '首頁查詢';
    case 'school': return '學校供餐資料';
    case 'company': return '廠商檔案';
    case 'demerits': return '臺北市團膳記點排行';
    case 'about': return '資料來源與計分說明';
    default: return '找不到頁面';
  }
}
const notFound = (msg: string): string =>
  `<div class="state"><h2>${esc(msg)}</h2><p><a href="#/">← 回首頁查詢</a></p></div>`;

/* ---------- HOME ---------- */
interface HomeState {
  q: string;
  city: string;
  district: string;
  level: string;
  mode: string;
  role: string;
  flagged: boolean;
  hasNews: boolean;
  sort: string;
}
const hs: HomeState = { q: '', city: '全部', district: '全部', level: '全部', mode: '全部', role: '全部', flagged: false, hasNews: false, sort: 'schools' };

function home(meta: Meta, schools: SchoolIdx[], companies: CompanyIdx[], query: URLSearchParams): { html: string; mount: () => void } {
  const tab = query.get('tab') === 'companies' ? 'companies' : 'schools';
  const roleQ = query.get('role');
  const flaggedQ = query.get('flagged') === '1';
  if (flaggedQ) {
    hs.flagged = true;
    hs.hasNews = false;
    hs.role = '全部';
    hs.q = '';
  } else if (roleQ) {
    hs.role = ({ caterer: '團膳廠商', supplier: '食材供應商', school_kitchen: '校內廚房' } as Record<string, string>)[roleQ] ?? '全部';
    hs.flagged = false;
    hs.hasNews = false;
    hs.q = '';
  } else if (query.get('reset') === '1') {
    hs.q = '';
    hs.flagged = false;
    hs.hasNews = false;
    hs.role = '全部';
  }
  const qEnc = (t: string, extra = '') => `#/?tab=${t}${extra}`;

  const kpi = (label: string, value: number | string, href?: string, hint = '') => {
    const inner = `<div class="kpi-value">${esc(value)}</div><div class="kpi-label">${label}</div>${hint ? `<div class="kpi-hint">${hint}</div>` : ''}`;
    return href ? `<a class="kpi link" href="${href}">${inner}</a>` : `<div class="kpi">${inner}</div>`;
  };
  const sample = meta.sample_mode
    ? `<div class="notice">目前為<strong>抽樣資料</strong>：已涵蓋 ${meta.school_count} 所學校（名錄共 ${meta.directory_school_count ?? '—'} 所），其餘學校尚未取得供餐資料。</div>`
    : '';

  const html = `
    <section class="hero">
      <h1>查查孩子學校的營養午餐，是誰做的？</h1>
      <p>涵蓋臺北市、新北市國小、國中與高中職。輸入學校名稱、行政區，或廠商名稱／統一編號，即可查看團膳廠商、食材供應商與公開紀錄。</p>
      <input id="q" class="search" type="search" placeholder="搜尋學校、行政區、廠商名稱或 8 碼統一編號…" autocomplete="off" value="${esc(hs.q)}" aria-label="搜尋" />
      <div id="crosshint" class="crosshint"></div>
    </section>
    ${sample}
    <section class="kpis">
      ${kpi('涵蓋學校數', meta.school_count, qEnc('schools') + '&reset=1', meta.directory_school_count ? `名錄共 ${meta.directory_school_count} 所` : '')}
      ${kpi('團膳廠商數', meta.caterer_count, qEnc('companies') + '&role=caterer')}
      ${kpi('食材供應商數', meta.supplier_count, qEnc('companies') + '&role=supplier')}
      ${kpi('需留意廠商數', meta.flagged_company_count, qEnc('companies') + '&flagged=1', '有食安／紀錄提醒')}
    </section>
    <div class="tabs" role="tablist">
      <a role="tab" class="${tab === 'schools' ? 'active' : ''}" href="${qEnc('schools')}">依學校查詢</a>
      <a role="tab" class="${tab === 'companies' ? 'active' : ''}" href="${qEnc('companies')}">依廠商反查</a>
    </div>
    <section class="filters" id="filters"></section>
    <section id="results"></section>`;

  const mount = () => {
    const filtersEl = document.getElementById('filters') as HTMLElement;
    const resultsEl = document.getElementById('results') as HTMLElement;
    const qEl = document.getElementById('q') as HTMLInputElement;
    const hintEl = document.getElementById('crosshint') as HTMLElement;

    const opt = (items: string[], cur: string) =>
      items.map((v) => `<option value="${esc(v)}"${v === cur ? ' selected' : ''}>${esc(v)}</option>`).join('');

    const norm = (s: string) => s.toLowerCase().replace(/\s+/g, '');

    const filterSchools = (ignoreFilters = false): SchoolIdx[] => {
      const q = norm(hs.q);
      return schools.filter((s) => {
        if (!ignoreFilters) {
          if (hs.city !== '全部' && s.city !== hs.city) return false;
          if (hs.district !== '全部' && s.district !== hs.district) return false;
          if (hs.level !== '全部' && s.level !== hs.level) return false;
          if (hs.mode !== '全部' && s.kitchen_mode !== hs.mode) return false;
        }
        if (!q) return true;
        return norm(`${s.name}${s.city}${s.district}${s.caterers.map((c) => c.name).join('')}`).includes(q);
      });
    };
    const filterCompanies = (ignoreFilters = false): CompanyIdx[] => {
      const q = norm(hs.q);
      let list = companies.filter((c) => {
        if (!ignoreFilters) {
          if (hs.role !== '全部') {
            const want: Role = hs.role === '團膳廠商' ? 'caterer' : hs.role === '食材供應商' ? 'supplier' : 'school_kitchen';
            if (!c.roles.includes(want)) return false;
          }
          if (hs.flagged && c.flag_count <= 0) return false;
          if (hs.hasNews && !(c.news_count && c.news_count > 0)) return false;
        }
        if (!q) return true;
        return norm(`${c.name}${c.ubn ?? ''}`).includes(q);
      });
      if (!ignoreFilters) {
        const byScore = (dir: 1 | -1) => (a: CompanyIdx, b: CompanyIdx) => {
          if (a.score == null && b.score == null) return b.tp_ntpc_school_count - a.tp_ntpc_school_count;
          if (a.score == null) return 1;
          if (b.score == null) return -1;
          return (a.score - b.score) * dir;
        };
        list = [...list].sort(
          hs.sort === 'low' ? byScore(1) : hs.sort === 'high' ? byScore(-1)
            : (a, b) => b.tp_ntpc_school_count - a.tp_ntpc_school_count,
        );
      }
      return list;
    };

    const schoolCard = (s: SchoolIdx): string => {
      const cat = s.caterers.length
        ? s.caterers.map((c) => `<span class="mini">${esc(c.name)} ${scorePill(c.score)}${demeritBadge(c.demerit_latest)}${c.has_flags ? ' <span title="有提醒">⚠️</span>' : ''}${c.news_count ? ` <span title="近一年有 ${c.news_count} 則食安相關新聞">📰${c.news_count}</span>` : ''}</span>`).join('')
        : '<span class="muted">尚無供餐單位資料</span>';
      return `<a class="card row" href="#/school/${s.school_id}">
        <div class="row-main">
          <div class="row-title">${esc(shortSchool(s.name, s.city, s.district))}</div>
          <div>${cityBadge(s.city, s.district)}${levelBadge(s.level)}${modeBadge(s.kitchen_mode)}</div>
          <div class="minis">${cat}</div>
        </div>
        <div class="row-side">
          <div><b>${s.supplier_count}</b> 家食材供應商</div>
          <div>三章一Q 比率 <b>${pct(s.cert_rate)}</b></div>
        </div>
      </a>`;
    };
    const companyCard = (c: CompanyIdx): string => {
      const count = `臺北／新北 <b>${c.tp_ntpc_school_count}</b> 所學校${c.nationwide_school_count != null ? `（全國 <b>${c.nationwide_school_count}</b> 所）` : ''}`;
      const scoreBlock = c.is_school_kitchen
        ? '<span class="pill na">不適用</span>'
        : `<span class="pill big ${scoreClass(c.score)}">${c.score == null ? '—' : c.score}</span>`;
      return `<a class="card row" href="#/company/${encodeURIComponent(c.key)}">
        <div class="row-main">
          <div class="row-title">${esc(c.name)}</div>
          <div>${roleBadges(c.roles)}${c.ubn ? `<span class="badge plain">統編 ${esc(c.ubn)}</span>` : ''}</div>
          <div>${c.is_school_kitchen ? '' : haccpBadge(c.haccp) + fdaBadge(c.fda_id)}${demeritBadge(c.demerit_latest)}${c.flag_count > 0 ? `<span class="badge warn">⚠️ ${c.flag_count} 則提醒</span>` : ''}${newsBadge(c.news_count)}</div>
          <div class="muted">${count}</div>
        </div>
        <div class="row-side score-side">${scoreBlock}</div>
      </a>`;
    };

    const PAGE = 60;
    let shown = PAGE;

    const drawFilters = () => {
      if (tab === 'schools') {
        const cities = ['全部', ...[...new Set(schools.map((s) => s.city))].sort()];
        const dists = ['全部', ...[...new Set(schools.filter((s) => hs.city === '全部' || s.city === hs.city).map((s) => s.district))].sort()];
        filtersEl.innerHTML = `
          <label>縣市 <select id="f-city">${opt(cities, hs.city)}</select></label>
          <label>行政區 <select id="f-dist">${opt(dists, hs.district)}</select></label>
          <label>學制 <select id="f-level">${opt(['全部', '國小', '國中', '高中職'], hs.level)}</select></label>
          <label>供餐模式 <select id="f-mode">${opt(['全部', '團膳', '自立廚房', '混合'], hs.mode)}</select></label>`;
        (document.getElementById('f-city') as HTMLSelectElement).onchange = (e) => {
          hs.city = (e.target as HTMLSelectElement).value; hs.district = '全部'; shown = PAGE; drawFilters(); draw();
        };
        (document.getElementById('f-dist') as HTMLSelectElement).onchange = (e) => { hs.district = (e.target as HTMLSelectElement).value; shown = PAGE; draw(); };
        (document.getElementById('f-level') as HTMLSelectElement).onchange = (e) => { hs.level = (e.target as HTMLSelectElement).value; shown = PAGE; draw(); };
        (document.getElementById('f-mode') as HTMLSelectElement).onchange = (e) => { hs.mode = (e.target as HTMLSelectElement).value; shown = PAGE; draw(); };
      } else {
        filtersEl.innerHTML = `
          <label>身分 <select id="f-role">${opt(['全部', '團膳廠商', '食材供應商', '校內廚房'], hs.role)}</select></label>
          <label class="check"><input type="checkbox" id="f-flag"${hs.flagged ? ' checked' : ''}/> 僅顯示有官方提醒</label>
          <label class="check"><input type="checkbox" id="f-news"${hs.hasNews ? ' checked' : ''}/> 📰 僅顯示有近期新聞</label>
          <label>排序 <select id="f-sort">
            <option value="schools"${hs.sort === 'schools' ? ' selected' : ''}>供餐學校數 高→低</option>
            <option value="low"${hs.sort === 'low' ? ' selected' : ''}>評分 低→高</option>
            <option value="high"${hs.sort === 'high' ? ' selected' : ''}>評分 高→低</option>
          </select></label>`;
        (document.getElementById('f-role') as HTMLSelectElement).onchange = (e) => { hs.role = (e.target as HTMLSelectElement).value; shown = PAGE; draw(); };
        (document.getElementById('f-flag') as HTMLInputElement).onchange = (e) => { hs.flagged = (e.target as HTMLInputElement).checked; shown = PAGE; draw(); };
        (document.getElementById('f-news') as HTMLInputElement).onchange = (e) => { hs.hasNews = (e.target as HTMLInputElement).checked; shown = PAGE; draw(); };
        (document.getElementById('f-sort') as HTMLSelectElement).onchange = (e) => { hs.sort = (e.target as HTMLSelectElement).value; shown = PAGE; draw(); };
      }
    };

    const draw = () => {
      let total = 0;
      let cards: string[];
      if (tab === 'schools') {
        const l = filterSchools();
        total = l.length;
        cards = l.slice(0, shown).map(schoolCard);
      } else {
        const l = filterCompanies();
        total = l.length;
        cards = l.slice(0, shown).map(companyCard);
      }
      let quickBox = '';
      if (hs.q.trim()) {
        if (tab === 'schools') {
          const cm = filterCompanies(true);
          if (cm.length) {
            quickBox = `<div class="quick-hits"><div class="qh-head"><b>🔍 符合「${esc(hs.q)}」的廠商（${cm.length} 間）</b>${cm.length > 4 ? `<a href="${qEnc('companies')}">查看全部 ${cm.length} 間 →</a>` : ''}</div><div class="list">${cm.slice(0, 4).map(companyCard).join('')}</div></div>`;
          }
        } else {
          const sm = filterSchools(true);
          if (sm.length) {
            quickBox = `<div class="quick-hits"><div class="qh-head"><b>🔍 符合「${esc(hs.q)}」的學校（${sm.length} 所）</b>${sm.length > 4 ? `<a href="${qEnc('schools')}">查看全部 ${sm.length} 所 →</a>` : ''}</div><div class="list">${sm.slice(0, 4).map(schoolCard).join('')}</div></div>`;
          }
        }
      }
      const listLabel = tab === 'schools' ? '學校' : '廠商';
      resultsEl.innerHTML = `${quickBox}<div class="count">${listLabel}結果共 ${total} 筆${total > shown ? `，顯示前 ${shown} 筆` : ''}</div>
        ${cards.length ? `<div class="list">${cards.join('')}</div>` : '<div class="state">沒有符合條件的結果。請調整關鍵字或篩選條件。</div>'}
        ${total > shown ? '<button id="more" class="btn">顯示更多</button>' : ''}`;
      const more = document.getElementById('more');
      if (more) more.onclick = () => { shown += PAGE; draw(); };

      // cross-tab hint
      if (hs.q.trim()) {
        const sc = filterSchools(true).length;
        const cc = filterCompanies(true).length;
        hintEl.innerHTML = `同時比對：<b>${sc}</b> 所學校（含供餐廠商名稱）、<b>${cc}</b> 間廠商`;
      } else hintEl.innerHTML = '';
    };

    qEl.oninput = () => { hs.q = qEl.value; shown = PAGE; draw(); };
    drawFilters();
    draw();
  };
  return { html, mount };
}

/* ---------- SCHOOL ---------- */
const fetchedAt = (meta: Meta): string =>
  new Date(meta.generated_at).toLocaleString('zh-TW', { hour12: false });
const PUBLIC_DATA_BASE = 'https://scsnake.github.io/school-lunch-watch/data';

function agentPromptBox(subtitle: string, oncePrompt: string, monitorPrompt: string): string {
  return `<section>
    <details class="card prompt-box">
      <summary>
        <span>🤖 給個人 AI 助理的調查／監控提示詞（${esc(subtitle)}）</span>
        <button class="btn sm" type="button" data-copy-active="1" data-copy="${esc(oncePrompt)}">📋 複製目前提示詞</button>
      </summary>
      <div class="ptabs" role="tablist">
        <button class="ptab active" type="button" data-ptab="once">🔍 單次深度調查</button>
        <button class="ptab" type="button" data-ptab="monitor">⏰ 每週自動監控（Muse / GrokBot / Claude Duet）</button>
      </div>
      <p class="muted pdesc" data-pdesc="once">適合貼給 ChatGPT、Claude、Gemini、Perplexity 做一次性的深度背景查核：</p>
      <p class="muted pdesc" data-pdesc="monitor" hidden>適合貼給支援雲端排程的 AI 助理（如 Meta Muse、xAI GrokBot、Claude Duet / Cowork），建立每週自動巡檢任務：</p>
      <pre class="prompt-pre" data-ppre="once">${esc(oncePrompt)}</pre>
      <pre class="prompt-pre" data-ppre="monitor" hidden>${esc(monitorPrompt)}</pre>
    </details>
  </section>`;
}

function schoolMonitorPrompt(s: School, meta: Meta): string {
  const catList = s.caterers.map((c) => `${c.name}${c.fda_id ? `（${c.fda_id}）` : ''}`).join('、') || '尚無資料';
  return `請幫我建立一個「每週一次」的排程監控任務（例如每週日 20:00 台北時間執行），持續追蹤「${s.name}」（${s.city}${s.district}，${s.level ?? ''}）的營養午餐安全與廠商動態（請使用繁體中文 zh-TW）。

【監控目標與基準資料（基準時間：${fetchedAt(meta)}）】
- 學校：${s.name}（目前供餐模式：${s.kitchen_mode}）
- 目前供餐廠商：${catList}
- 本站公開 JSON 快照：${PUBLIC_DATA_BASE}/schools/${s.school_id}.json

【每次執行請檢查近 7 天的新增變動】
1. 讀取上方 JSON 快照（或查核教育部 fatraceschool），確認是否有「更換團膳廠商」或「新增食安提醒」。
2. 搜尋近 7 天新聞與官方公告（doe.gov.taipei、health.gov.taipei、health.ntpc.gov.tw、fda.gov.tw）：上述團膳廠商或該校是否有食安違規、裁罰、扣點、異物、食物中毒或抽驗不合格。
3. 查核政府電子採購網（pcc.g0v.ronny.tw）是否有該校最新的午餐招標或決標異動。

【輸出與安全規則】
- 僅回報「近 7 天新增」的事項，每則附日期與原始連結；若無任何變動，只需回覆一行：「本週（YYYY/MM/DD）無新增食安、裁罰或換廠商紀錄」。
- 若特定官方網站當機或無法存取，請明確回報「來源無法連線」，切勿重複拿舊新聞充當新消息。
- 唯讀原則：僅整理資訊給我，切勿自動寄信或聯繫學校與廠商。`;
}

function companyMonitorPrompt(c: Company, meta: Meta): string {
  const p = c.profile;
  const ubn = c.ubn ?? p.ubn ?? '無';
  const roleText = c.roles.map((r) => ROLE_LABEL[r] ?? r).join('／');
  return `請幫我建立一個「每週一次」的排程監控任務（例如每週日 20:00 台北時間執行），持續追蹤學校營養午餐廠商「${c.name}」（角色：${roleText}；統一編號：${ubn}；食藥署登錄字號：${p.fda_id ?? '無'}）的公開食安與營運風險（請使用繁體中文 zh-TW）。

【監控目標與基準資料（基準時間：${fetchedAt(meta)}）】
- 經濟部狀態：${p.moea_status ?? '未知'}；雙北供餐／供貨學校數：${c.tp_ntpc_school_count} 所${c.nationwide_school_count != null ? `（全國 ${c.nationwide_school_count} 所）` : ''}
- 本站公開 JSON 快照：${PUBLIC_DATA_BASE}/companies/${encodeURIComponent(c.key)}.json

【每次執行請檢查近 7 天的新增變動】
1. 搜尋近 7 天新聞與政府網站（site:gov.tw）：以 "${c.name}" 與統編 ${ubn} 查核食藥署（fda.gov.tw）、臺北市教育局／衛生局（doe.gov.taipei、health.gov.taipei）、新北市衛生局（health.ntpc.gov.tw）是否有新增裁罰、記點、停餐、抽驗不合格、異物或食物中毒事件。
2. 查核本站 JSON 快照與政府電子採購網（pcc.g0v.ronny.tw）：是否有新決標、停權、評分變動或服務校數大幅異常增減。
3. 留意外界對其餐具容器、冷鏈儲存、烹調衛生或配送延遲／保溫不足之投訴與稽查新聞。

【輸出與安全規則】
- 以統一編號（${ubn}）或食藥署登錄字號交叉核對，區分「官方裁罰」與「同名／未核實傳聞」。
- 僅回報「近 7 天新增」事項並附來源連結；若無變動，只需回覆一行：「本週（YYYY/MM/DD）無新增食安、裁罰或異常變動」。
- 若官方網站無法連線，請明確標示失敗來源，切勿重播舊消息；僅回報給我，切勿自動聯繫廠商或學校。`;
}

function schoolPrompt(s: School, meta: Meta): string {
  const catList = s.caterers.map((c) => `${c.name}${c.fda_id ? `（食藥署登錄字號：${c.fda_id}）` : ''}`).join('、') || '尚無資料';
  const topSup = s.suppliers.slice(0, 8).map((x) => `${x.name}${x.ubn ? `（統編 ${x.ubn}）` : ''}`).join('、') || '尚無資料';
  return `請幫我針對「${s.name}」（${s.city}${s.district}，供餐模式：${s.kitchen_mode}）的營養午餐做一份客觀、重證據的家長背景調查報告（請使用繁體中文 zh-TW，並附上來源連結與日期）。

【目前靜態快照資訊（抓取時間：${fetchedAt(meta)}，期間：${meta.period_start}～${meta.period_end}）】
- 目前供餐單位／團膳廠商：${catList}
- 主要食材供應商（前 8 家）：${topSup}
- 抽查三章一Q 比率：${pct(s.stats.cert_rate)}

【請協助查核以下來源】
1. 學校官網「午餐專區」或午餐供應委員會會議紀錄（招標評選、家長滿意度、餐費與留樣／稽查紀錄）。
2. 上述團膳廠商與主要食材供應商在近 3 年的新聞、${s.city}政府教育局／衛生局公告（doe.gov.taipei、health.gov.taipei、health.ntpc.gov.tw）與食藥署查核／抽驗紀錄（fda.gov.tw/Testing）。
3. 政府電子採購網（pcc.g0v.ronny.tw）該校近 3 年營養午餐標案得標與履約情形。
4. 雙北家長社群或論壇對該校午餐口味、菜量與供餐品質的實際回饋。

【分析時請特別納入以下考量】
- 團膳製程與食安標準：餐具／容器材質（如 304 不鏽鋼）與清洗消毒、食材冷鏈儲存、烹調中心溫度與 48 小時留樣、配送時間（原則 ≤4 小時）與熱食保溫（≥60°C）。
- 區分事實與推測：請明確區分「官方裁罰／記點（以統編或登錄字號核實）」、「僅名稱相符的資料」與「社群傳聞」，並標示資訊缺口。`;
}

function companyPrompt(c: Company, meta: Meta): string {
  const p = c.profile;
  const ubn = c.ubn ?? p.ubn ?? '無';
  const roleText = c.roles.map((r) => ROLE_LABEL[r] ?? r).join('／');
  const haccpText = c.hygiene?.haccp_factory?.matched ? '食藥署 HACCP 餐盒工廠名單有收錄' : (p.haccp ? '教育部平臺有填報' : '公開名單未查得');
  const demLat = c.taipei_demerits?.latest;
  const demLine = demLat
    ? `\n- 臺北市午餐記點（${demLat.label}，供餐 ${demLat.taipei_schools} 校）：平均每校記小點 ${demLat.minor_avg.toFixed(1)}、記大點 ${demLat.major_avg.toFixed(1)}`
    : '';
  return `請幫我針對臺灣學校營養午餐相關廠商「${c.name}」（角色：${roleText}；統一編號：${ubn}；食藥署登錄字號：${p.fda_id ?? '無'}）做一份客觀、重證據的家長盡職調查報告（請使用繁體中文 zh-TW，並附上來源連結與日期）。

【目前靜態快照資訊（抓取時間：${fetchedAt(meta)}，期間：${meta.period_start}～${meta.period_end}）】
- 經濟部登記狀態：${p.moea_status ?? '未知'}；地址：${trimAddr(p.address) || '未知'}；負責人：${p.representative ?? '未知'}
- HACCP 狀態：${haccpText}；雙北供餐／供貨學校數：${c.tp_ntpc_school_count} 所${c.nationwide_school_count != null ? `（全國 ${c.nationwide_school_count} 所）` : ''}
- 目前站內公開紀錄提醒數：${c.flag_count} 則${demLine}

【請協助查核以下來源】
1. 食藥署「食品查核及檢驗資訊平台」（fda.gov.tw/Testing）：GHP 稽查、抽驗不合格與食安法裁罰紀錄。
2. 臺北市教育局／衛生局（doe.gov.taipei、health.gov.taipei）與新北市衛生局（health.ntpc.gov.tw）新聞稿、團膳記點／停餐公告與抽驗 PDF。
3. 司法院裁判書系統（judgment.judicial.gov.tw）與政府電子採購網（pcc.g0v.ronny.tw）：是否有履約爭議、停權、食安訴訟或大量集中得標情形。
4. 商業登記關聯（company.g0v.ronny.tw）：負責人或同一地址是否曾有更名、停業或關聯團膳／食材公司。
5. 近 5 年媒體新聞與家長論壇：異物、食物中毒、遲送餐或衛生缺失報導。

【分析時請特別納入以下考量】
- 團膳關鍵營運風險：產能負荷（服務校數與每日最大安全生產量是否過度集中）、餐具容器清洗與材質標準、冷鏈儲存、烹調中心溫度與 48 小時留樣、配送時程（≤4 小時）與保溫（≥60°C）。
- 證據嚴謹度：請以統一編號（${ubn}）或食藥署登錄字號交叉核對，避免同名不同公司誤判；明確區分「官方裁罰紀錄」、「已改善之限期改正」與「未核實傳聞」。`;
}

function schoolView(s: School, meta: Meta): string {
  const caterers = s.caterers.map((c) => {
    const badge = c.is_school_kitchen
      ? '<span class="badge role-school_kitchen">校內自立／他校供餐廚房</span>'
      : scorePill(c.score);
    return `<div class="card caterer">
      <div class="caterer-head"><h3>${esc(c.name)}</h3>${badge}</div>
      <div>${c.is_school_kitchen ? '' : haccpBadge(c.haccp) + fdaBadge(c.fda_id)}${demeritBadge(c.demerit_latest, { href: `#/company/${encodeURIComponent(c.key)}?section=demerits` })}${c.has_flags ? '<span class="badge warn">⚠️ 有提醒</span>' : ''}${newsBadge(c.news_count, { href: `#/company/${encodeURIComponent(c.key)}?section=news` })}</div>
      <dl class="kv">
        ${c.kitchen_type_label ? `<dt>廚房類型</dt><dd>${esc(c.kitchen_type_label)}</dd>` : ''}
        ${c.fda_id ? `<dt>食藥署登錄字號</dt><dd>${esc(c.fda_id)}</dd>` : ''}
        <dt>期間供餐日數</dt><dd>${c.serving_days} 日${c.first_day ? `（${esc(c.first_day)} ～ ${esc(c.last_day ?? '')}）` : ''}</dd>
        ${trimAddr(c.address) ? `<dt>地址</dt><dd>${esc(trimAddr(c.address))}</dd>` : ''}
      </dl>
      <a class="btn primary" href="#/company/${encodeURIComponent(c.key)}">查看廠商檔案與反查其他學校 →</a>
    </div>`;
  }).join('');

  const menus = s.recent_menus.map((m) => `
    <details class="card menu"${s.recent_menus[0] === m ? ' open' : ''}>
      <summary><b>${esc(m.date)}</b>　<span class="muted">${esc(m.kitchen_name)}</span>${m.calorie ? `　<span class="badge plain">${esc(m.calorie)} 大卡</span>` : ''}</summary>
      <ul class="dishes">${m.dishes.map((d) => `<li><span class="dtype">${esc(d.type)}</span>${esc(d.name.replace(/\d{8}$/, ''))}</li>`).join('')}</ul>
    </details>`).join('');

  return `
    <nav class="crumb"><a href="#/">首頁查詢</a> › <span>${esc(s.name)}</span></nav>
    <section class="titlebar">
      <h1>${esc(shortSchool(s.name, s.city, s.district))}</h1>
      <div>${cityBadge(s.city, s.district)}${modeBadge(s.kitchen_mode)}</div>
      <div class="stat-row">
        <div><b>${pct(s.stats.cert_rate)}</b><span>三章一Q 比率</span></div>
        <div><b>${s.stats.supplier_count ?? s.suppliers.length}</b><span>食材供應商</span></div>
        ${s.stats.avg_caterer_score != null ? `<div><b>${num(s.stats.avg_caterer_score)}</b><span>團膳平均評分</span></div>` : ''}
        ${s.stats.sampled_days != null ? `<div><b>${s.stats.sampled_days}</b><span>抽查供餐日</span></div>` : ''}
      </div>
      <p class="muted snap-note">靜態資料抓取時間：${esc(fetchedAt(meta))}｜資料期間：${esc(meta.period_start)} ～ ${esc(meta.period_end)}（共 ${meta.days} 日；如需當日最新菜單，請點下方「即時查詢教育部最新菜單」）</p>
    </section>
    <section>
      <h2>供餐單位／團膳廠商</h2>
      <div class="grid">${caterers || '<div class="state">無供餐單位資料</div>'}</div>
    </section>
    <section>
      <h2>主要食材供應商</h2>
      <p class="muted">統計自本次抽查供餐日的食材登錄；「三章一Q」指 CAS、有機、產銷履歷、食品追溯 QR Code 等認證。</p>
      <div class="filters"><label>篩選 <input id="sup-q" type="search" placeholder="供應商名稱或統編"/></label>
        <label>排序 <select id="sup-sort">
          <option value="lines">食材筆數 高→低</option>
          <option value="freq">供貨天數 高→低</option>
          <option value="cert">三章一Q 高→低</option>
          <option value="score">評分 低→高</option>
        </select></label></div>
      <div class="table-wrap"><table class="tbl"><thead><tr><th>供應商</th><th>統編</th><th class="r">供貨天數</th><th class="r">食材筆數</th><th class="r">三章一Q</th><th class="r">評分</th><th></th></tr></thead>
      <tbody id="sup-body"></tbody></table></div>
    </section>
    <section>
      <div class="h2-row"><h2>近期午餐菜單</h2>
        <button class="btn live" id="live-menu-btn" type="button">🔄 即時查詢教育部最新菜單</button></div>
      <div id="live-menu-out"></div>
      ${menus || '<div class="state">無菜單資料</div>'}
    </section>
    ${agentPromptBox('針對本校午餐與廠商', schoolPrompt(s, meta), schoolMonitorPrompt(s, meta))}`;
}

const FATRACE = 'https://fatraceschool.k12ea.gov.tw';
const hhmmss = (): string => new Date().toLocaleTimeString('zh-TW', { hour12: false });
const ymd = (d: Date): string =>
  `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
interface LiveApi<T> { result: number; data: T }
async function fatrace<T>(path: string): Promise<T> {
  const r = await fetch(FATRACE + path, { headers: { Accept: 'application/json', 'X-Requested-With': 'XMLHttpRequest' } });
  if (!r.ok) throw new Error(`HTTP ${r.status}`);
  const b = (await r.json()) as LiveApi<T>;
  if (b.result !== 1) throw new Error('API 回傳非成功狀態');
  return b.data;
}
const liveError = (e: unknown): string =>
  `<div class="callout warn"><p>⚠️ 無法即時連線到教育部平臺（可能是瀏覽器跨網域 CORS 限制、網路中斷或平臺暫時無法使用）。</p>
   <p class="muted">${esc(e instanceof Error ? e.message : String(e))}。請改看下方的預先整理資料，或直接前往 ${ext(FATRACE, '教育部食材登錄平臺')}。</p></div>`;

function mountLiveMenu(s: School): void {
  const btn = document.getElementById('live-menu-btn') as HTMLButtonElement | null;
  const out = document.getElementById('live-menu-out') as HTMLElement | null;
  if (!btn || !out) return;
  btn.onclick = async () => {
    btn.disabled = true;
    out.innerHTML = '<div class="state">查詢中…</div>';
    try {
      const today = new Date();
      const from = new Date(today.getTime() - 7 * 86400000);
      type Meal = { BatchDataId: string; MenuDate: string; KitchenName?: string; Calorie?: string };
      const meals = await fatrace<Meal[]>(
        `/offered/meal?SchoolId=${s.school_id}&period=${ymd(from)},${ymd(today)}&KitchenId=all&MenuType=1`);
      const latestDates = [...new Set(meals.map((m) => m.MenuDate.slice(0, 10)))].sort().reverse().slice(0, 3);
      const picked = meals.filter((m) => latestDates.includes(m.MenuDate.slice(0, 10)));
      type Dish = { DishName: string; DishType?: string; DishOrder?: number };
      type Ing = { IngredientName?: string; SupplierName?: string; SupplierCompanyId?: string };
      const blocks = await Promise.all(picked.map(async (m) => {
        const [dishes, ings] = await Promise.all([
          fatrace<Dish[]>(`/dish?BatchDataId=${m.BatchDataId}`),
          fatrace<Ing[]>(`/ingredient?BatchDataId=${m.BatchDataId}`),
        ]);
        const sup = new Map<string, number>();
        ings.forEach((i) => { const n = i.SupplierName || '未填供應商'; sup.set(n, (sup.get(n) ?? 0) + 1); });
        dishes.sort((a, b) => (a.DishOrder ?? 0) - (b.DishOrder ?? 0));
        return `<details class="card menu" open>
          <summary><b>${esc(m.MenuDate.slice(0, 10))}</b>　<span class="muted">${esc(m.KitchenName ?? '')}</span></summary>
          <ul class="dishes">${dishes.map((d) => `<li><span class="dtype">${esc(d.DishType ?? '')}</span>${esc(d.DishName.replace(/\d{8}$/, ''))}</li>`).join('')}</ul>
          <p><b>食材供應商（${ings.length} 筆食材）：</b>${[...sup].map(([n, c]) => `${esc(n)}（${c}）`).join('、') || '無資料'}</p></details>`;
      }));
      out.innerHTML = `<div class="live-badge">🟢 即時抓自 fatraceschool.k12ea.gov.tw｜查詢時間 ${hhmmss()}</div>`
        + (blocks.join('') || '<div class="state">近 7 日內教育部平臺沒有午餐供餐資料。</div>');
    } catch (e) {
      out.innerHTML = liveError(e);
    } finally {
      btn.disabled = false;
    }
  };
}

function bindCopyButtons(): void {
  document.querySelectorAll<HTMLElement>('.prompt-box').forEach((box) => {
    const copyBtn = box.querySelector<HTMLButtonElement>('[data-copy-active]');
    box.querySelectorAll<HTMLButtonElement>('[data-ptab]').forEach((tabBtn) => {
      tabBtn.onclick = () => {
        const key = tabBtn.dataset.ptab!;
        box.querySelectorAll<HTMLButtonElement>('[data-ptab]').forEach((b) => b.classList.toggle('active', b === tabBtn));
        box.querySelectorAll<HTMLElement>('[data-pdesc]').forEach((el) => { el.hidden = el.dataset.pdesc !== key; });
        box.querySelectorAll<HTMLElement>('[data-ppre]').forEach((el) => { el.hidden = el.dataset.ppre !== key; });
        const activePre = box.querySelector<HTMLElement>(`[data-ppre="${key}"]`);
        if (copyBtn && activePre) copyBtn.dataset.copy = activePre.textContent ?? '';
      };
    });
  });
  document.querySelectorAll<HTMLButtonElement>('[data-copy]').forEach((b) => {
    b.onclick = async (ev) => {
      ev.preventDefault();
      ev.stopPropagation();
      const val = b.dataset.copy ?? '';
      const orig = b.textContent ?? '';
      try {
        await navigator.clipboard.writeText(val);
        b.textContent = '✅ 已複製';
        setTimeout(() => { b.textContent = orig; }, 1500);
      } catch {
        b.textContent = '請手動選取複製';
        setTimeout(() => { b.textContent = orig; }, 1500);
      }
    };
  });
}

function mountSchool(s: School): void {
  mountLiveMenu(s);
  bindCopyButtons();
  const body = document.getElementById('sup-body') as HTMLElement;
  const qEl = document.getElementById('sup-q') as HTMLInputElement;
  const sortEl = document.getElementById('sup-sort') as HTMLSelectElement;
  const draw = () => {
    const q = qEl.value.trim().toLowerCase();
    const list = s.suppliers.filter((x) => !q || `${x.name}${x.ubn ?? ''}`.toLowerCase().includes(q));
    const v = sortEl.value;
    list.sort((a, b) =>
      v === 'freq' ? b.frequency - a.frequency
        : v === 'cert' ? (b.cert_rate ?? -1) - (a.cert_rate ?? -1)
          : v === 'score' ? (a.score ?? 999) - (b.score ?? 999)
            : b.lines - a.lines);
    body.innerHTML = list.length
      ? list.map((x) => `<tr>
        <td data-l="供應商">${esc(x.name)}${x.has_flags ? ' <span title="有提醒">⚠️</span>' : ''}</td>
        <td data-l="統編">${esc(x.ubn ?? '—')}</td>
        <td class="r" data-l="供貨天數">${x.frequency}</td>
        <td class="r" data-l="食材筆數">${x.lines}</td>
        <td class="r" data-l="三章一Q">${pct(x.cert_rate)}</td>
        <td class="r" data-l="評分">${scorePill(x.score)}</td>
        <td><a href="#/company/${encodeURIComponent(x.key)}">反查 →</a></td></tr>`).join('')
      : '<tr><td colspan="7" class="muted">沒有符合的供應商</td></tr>';
  };
  qEl.oninput = draw; sortEl.onchange = draw; draw();
}

/* ---------- COMPANY ---------- */
const HYGIENE_NOTE = `<p class="callout warn"><b>透明度說明：</b>上述每日溫度、容器抽檢與配送時程紀錄<b>目前未納入政府開放資料</b>，
  家長可透過學校「午餐供應委員會」調閱查核紀錄。</p>`;

function hygieneSection(c: Company): string {
  const h: Hygiene | null | undefined = c.hygiene;
  const item = (title: string, ok: boolean, detail: string, src: string) => `<div class="card chk ${ok ? 'ok' : 'none'}">
    <div class="chk-title">${ok ? '✅' : '➖'} ${esc(title)}</div><div class="chk-body">${detail}</div>
    <div class="muted chk-src">${esc(src)}</div></div>`;
  const miss = '<span class="muted">未在名單中找到（名稱完全比對）；不代表未通過。</span>';
  const f = h?.haccp_factory, ce = h?.haccp_cert, t2 = h?.tier2_qc;
  const ghp = h?.ghp_grades ?? [];
  const people = [
    c.nutritionist ?? c.profile.nutritionist ? `營養師：${esc(c.nutritionist ?? c.profile.nutritionist)}` : '',
    c.chef ?? c.profile.chef ? `廚師：${esc(c.chef ?? c.profile.chef)}` : '',
    c.qualifier ? `衛生管理人員：${esc(c.qualifier)}` : '',
  ].filter(Boolean);
  const grid = [
    item('TFDA 餐盒工廠 HACCP 符合性稽查', !!f?.matched,
      f?.matched ? `${esc(f.category ?? '餐盒食品工廠')}${f.max_daily_meals ? `；每日最大安全生產量 <b>${esc(f.max_daily_meals)}</b> 餐食份` : '；名單未公布每日最大安全生產量'}` : miss,
      '食藥署開放資料 InfoId=28'),
    item('TFDA HACCP 衛生評鑑證書', !!ce?.matched,
      ce?.matched ? `證書 ${esc(ce.cert_no ?? '')}｜狀態 <b>${esc(ce.status ?? '未知')}</b>｜效期 ${esc(ce.valid_until ?? '未知')}${ce.max_daily_meals ? `｜最大安全生產量 ${esc(ce.max_daily_meals)}` : ''}${ce.manager && ce.manager !== '無歷史資料' ? `｜專責人員 ${esc(ce.manager)}` : ''}` : miss,
      '食藥署開放資料 InfoId=17'),
    item('TFDA 第二級品管驗證', !!t2?.matched,
      t2?.matched ? `${esc(t2.category ?? '')}｜效期 ${esc(t2.valid_until ?? '未知')}　<span class="badge plain">${esc(MATCH_LABEL[t2.match ?? ''] ?? t2.match ?? '')}</span>` : miss,
      '食藥署開放資料 InfoId=192'),
    item('GHP 餐飲衛生管理分級評核', ghp.length > 0,
      ghp.length ? ghp.map((g) => `<b>${esc(g.grade)}</b>${g.year ? `（${esc(g.year)} 年度）` : ''} <span class="muted">${g.source === 'taipei_ghp' ? '臺北市' : '食藥署'}</span>`).join('、') : miss,
      '食藥署 InfoId=10／臺北市資料大平臺'),
    item('專責人員', people.length > 0, people.length ? people.join('<br>') : '<span class="muted">學校平臺未填報</span>', '教育部食材登錄平臺廚房資料'),
  ].join('');
  return `<section>
    <h2>團膳製程、儲運與衛生標準檢核</h2>
    <h3>官方檢核與認證狀態</h3>
    <div class="grid chk-grid">${grid}</div>
    <h3>製程／容器／儲存／烹調／配送法定規範與公開缺口說明</h3>
    <details class="card ref" open><summary>查看四項法定規範摘要</summary>
      <dl class="kv">
        <dt>餐具與容器</dt><dd>須符合食品器具容器包裝衛生標準（如 304 不鏽鋼）、清洗消毒檢驗。</dd>
        <dt>食材儲存與冷鏈</dt><dd>冷藏 ≤7°C、冷凍 ≤-18°C、先進先出與生熟食分區。</dd>
        <dt>烹調規範與留樣</dt><dd>中心溫度達標（一般 ≥75°C、高風險 ≥85°C）、每餐留樣 200g 冷藏保存 48 小時。</dd>
        <dt>配送與保溫</dt><dd>烹調完成至食用原則不超過 4 小時、熱食保溫 ≥60°C。</dd>
      </dl>${HYGIENE_NOTE}</details>
  </section>`;
}

function taipeiDemeritsSection(c: Company): string {
  const td = c.taipei_demerits;
  if (!td || !td.semesters.length) return '';
  const fetched = td.fetched_at
    ? new Date(td.fetched_at).toLocaleDateString('zh-TW')
    : '未知';
  const rows = td.semesters.map((s) => {
    const minorCls = s.minor_avg >= 1.0 ? 'demerit-num-high' : '';
    const majorCls = s.major_avg > 0 ? 'demerit-num-major' : '';
    return `<tr>
      <td data-l="學期"><b>${esc(s.label)}</b></td>
      <td data-l="期間" class="muted">${esc(s.start_date ?? '—')} ～ ${esc(s.end_date ?? '—')}</td>
      <td class="r" data-l="臺北市供餐校數">${s.taipei_schools}</td>
      <td class="r ${minorCls}" data-l="平均1校記小點"><b>${s.minor_avg.toFixed(1)}</b></td>
      <td class="r ${majorCls}" data-l="平均1校記大點"><b>${s.major_avg.toFixed(1)}</b></td>
      <td data-l="更新日期">${esc(s.updated_at ?? '—')}</td>
    </tr>`;
  }).join('');
  return `<section id="taipei-demerits-section" class="jump-block">
    <div class="h2-row">
      <h2>臺北市午餐團膳廠商平均缺失記點紀錄（${td.semesters.length} 學期）</h2>
      <a class="btn sm" href="#/taipei-demerits">查看全市 18 家記點排行 →</a>
    </div>
    <p class="muted">來源：${ext('https://eatingright.tp.edu.tw/checkpo/index.php', '臺北市學校午餐記點查詢')} ${LOGIN_BADGE}｜快照擷取日期：${esc(fetched)}｜表列廠商名稱：<b>${esc(td.vendor_name)}</b> <span class="badge plain">${esc(MATCH_LABEL[td.match] ?? td.match)}</span></p>
    <div class="table-wrap"><table class="tbl">
      <thead><tr><th>學期</th><th>學期期間</th><th class="r">臺北市供餐校數</th><th class="r">平均1校記小點</th><th class="r">平均1校記大點</th><th>更新日期</th></tr></thead>
      <tbody>${rows}</tbody>
    </table></div>
    <p class="muted snap-note">說明：「平均 1 校記點數 ＝ 該學期總記點數 ÷ 臺北市供餐學校數」；本系統須以臺北市校園單一簽入帳號於本機更新，不列入 GitHub Actions 每週自動抓取。</p>
  </section>`;
}

function companyView(c: Company, meta: Meta): string {
  const p = c.profile;
  const kv = (k: string, v: string | null | undefined) => (v ? `<dt>${k}</dt><dd>${esc(v)}</dd>` : '');

  const scoreBox = c.is_school_kitchen || c.score == null
    ? `<div class="scorebox na"><div class="ring na"><span>不適用</span></div>
       <p>校內廚房不適用商業評分。學校自立廚房不屬商業登記廠商，本站僅呈現其食材登錄的可追溯資料。</p></div>`
    : `<div class="scorebox"><div class="ring ${scoreClass(c.score)}" style="--p:${c.score}"><span>${c.score}</span></div>
       <p>總分 0–100。綠色 ≥ 80、黃色 60–79、紅色 &lt; 60。</p></div>`;

  const breakdown = c.score_breakdown.length
    ? `<table class="tbl"><thead><tr><th>項目</th><th>得分</th><th>說明</th></tr></thead><tbody>${c.score_breakdown.map((b) => {
      const ratio = b.max_points ? Math.max(0, Math.min(1, b.points / b.max_points)) : 0;
      const cls = ratio >= 0.8 ? 'good' : ratio >= 0.5 ? 'mid' : 'bad';
      return `<tr><td data-l="項目">${esc(b.label)}</td>
        <td data-l="得分"><div class="bar"><i class="${cls}" style="width:${ratio * 100}%"></i></div><b>${num(b.points)}</b> / ${num(b.max_points)}</td>
        <td data-l="說明" class="muted">${esc(b.detail)}</td></tr>`;
    }).join('')}</tbody></table>` : '';

  const unavailable = meta.sources.filter((s) => s.status !== 'ok');
  const okPublic = meta.sources.filter((s) => s.status === 'ok' && !isLoginSource(s));
  const okLogin = meta.sources.filter((s) => s.status === 'ok' && isLoginSource(s));
  const coverage = `<div class="callout">
    <h3>資料涵蓋範圍與抓取時間</h3>
    <p><b>靜態資料抓取時間：</b>${esc(fetchedAt(meta))}（涵蓋期間：${esc(meta.period_start)} ～ ${esc(meta.period_end)}，共 ${meta.days} 日）</p>
    ${c.coverage_note ? `<p>${esc(c.coverage_note)}</p>` : ''}
    <p><b>已取得的公開紀錄來源：</b>${okPublic.map((s) => esc(s.name)).join('、') || '無'}。</p>
    ${okLogin.length ? `<p><b>已取得之需登入來源（手動快照）：</b></p>
    <ul class="src-reasons">${okLogin.map((s) => `<li>${LOGIN_BADGE} <b>${ext(s.url, s.name) || esc(s.name)}</b>：${esc(s.note)}</li>`).join('')}</ul>` : ''}
    ${unavailable.length ? `<p><b>目前無法取得或僅部分可用之來源與原因：</b></p>
    <ul class="src-reasons">${unavailable.map((s) => `<li>${isLoginSource(s) ? `${LOGIN_BADGE} ` : ''}<b>${ext(s.url, s.name) || esc(s.name)}</b>（${STATUS_LABEL[s.status]}）：${esc(s.note)}</li>`).join('')}</ul>
    <p class="muted">這些來源缺漏時，「公開紀錄訊號」可能偏高；<b>沒有紀錄不等於沒有違規</b>。請利用下方「手動查證」按鈕或 AI 調查提示詞進行補充查核。</p>` : ''}
  </div>`;

  const ubnVal = c.ubn ?? p.ubn ?? '';
  const gNewsQ = `"${c.name}" (食安 OR 違規 OR 裁罰 OR 記點 OR 扣點 OR 異物 OR 食物中毒 OR 稽查)`;
  const gGovQ = `"${c.name}" site:gov.tw (裁罰 OR 稽查 OR 抽驗 OR 記點 OR 違規)`;
  const manualVerify = `<div class="card verify-box">
    <div class="h2-row">
      <h3>手動查證官方網站與公開新聞</h3>
      <div class="copy-row">
        <button class="btn sm" type="button" data-copy="${esc(c.name)}">📋 複製廠商名稱</button>
        ${ubnVal ? `<button class="btn sm" type="button" data-copy="${esc(ubnVal)}">📋 複製統編 ${esc(ubnVal)}</button>` : ''}
      </div>
    </div>
    <p class="muted">部分衛生稽查、扣點或新聞資料無法自動抓取，可點擊下方連結另開新分頁查證（部分官方站點不支援網址帶入關鍵字，可先點右上角複製名稱／統編貼上查詢）：</p>
    <div class="verify-links">
      <a class="vlink primary" href="https://www.google.com/search?q=${encodeURIComponent(gNewsQ)}" target="_blank" rel="noopener noreferrer">🔍 Google 食安／違規新聞查證 ↗</a>
      <a class="vlink primary" href="https://www.google.com/search?q=${encodeURIComponent(gGovQ)}" target="_blank" rel="noopener noreferrer">🏛️ Google 政府網站公告查證 (gov.tw) ↗</a>
      <a class="vlink" href="https://www.fda.gov.tw/Testing/index.aspx" target="_blank" rel="noopener noreferrer">食藥署 食品查核及檢驗平台 ↗</a>
      <a class="vlink" href="https://imap.health.gov.taipei/" target="_blank" rel="noopener noreferrer">臺北市食藥粧網路地圖 iMAP ↗</a>
      <a class="vlink" href="https://eatingright.tp.edu.tw/checkpo/index.php" target="_blank" rel="noopener noreferrer">臺北市午餐記點查詢（需校園 SSO 登入） ↗</a>
      <a class="vlink" href="https://www.health.ntpc.gov.tw/" target="_blank" rel="noopener noreferrer">新北市衛生局 食品查驗公告 ↗</a>
      <a class="vlink" href="https://pcc.g0v.ronny.tw/tender/search?query=${encodeURIComponent(c.name)}" target="_blank" rel="noopener noreferrer">g0v 政府標案查詢（已帶入廠名） ↗</a>
      ${ubnVal ? `<a class="vlink" href="https://company.g0v.ronny.tw/id/${encodeURIComponent(ubnVal)}" target="_blank" rel="noopener noreferrer">g0v 公司登記（已帶入統編） ↗</a>` : ''}
    </div>
  </div>`;

  const recs = c.records.length
    ? `<ul class="timeline">${c.records.map((r) => `<li>
        <div><b>${esc(r.date ?? '日期未知')}</b> <span class="badge warn">${esc(KIND_LABEL[r.kind] ?? r.kind)}</span>
        ${r.match ? `<span class="badge plain">${esc(MATCH_LABEL[r.match] ?? r.match)}</span>` : ''}
        ${r.verified === false ? '<span class="badge off">未核實</span>' : ''}</div>
        <div>${esc(r.title)}${r.points ? `　<span class="muted">（扣 ${r.points} 分）</span>` : ''}</div>
        <div class="muted">來源：${esc(r.source_name)}${r.source === 'eatingright' ? ` ${LOGIN_BADGE}` : ''} ${ext(r.url, '原始資料')}</div></li>`).join('')}</ul>`
    : '<p class="muted">未找到符合的公開違規／抽驗紀錄（請參考上方資料涵蓋範圍）。</p>';

  const shared = c.shared_links.length
    ? `<div class="callout warn"><h3>⚠️ 關聯廠商提醒</h3>${c.shared_links.map((l) => `
      <p>${esc(SHARED_LABEL[l.type] ?? l.type)}：<b>${esc(l.value)}</b>　同樣登記的廠商：
      ${l.companies.map((o) => `<a href="#/company/${encodeURIComponent(o.key)}">${esc(o.name)}</a>`).join('、')}</p>`).join('')}
      <p class="muted">相同地址或負責人不代表違規，僅供交叉參考。</p></div>` : '';

  const tenders = c.pcc_tenders.length
    ? `<div class="table-wrap"><table class="tbl"><thead><tr><th>決標日期</th><th>招標單位</th><th>標案名稱</th><th></th></tr></thead><tbody>
      ${c.pcc_tenders.map((t) => `<tr><td data-l="日期">${esc(t.date ?? '—')}</td><td data-l="單位">${esc(t.unit_name)}</td><td data-l="標案">${esc(t.title)}</td><td>${ext(t.url, '公告')}</td></tr>`).join('')}
      </tbody></table></div>`
    : '<p class="muted">未找到近期政府午餐相關決標紀錄（僅查詢團膳廠商）。</p>';

  const countLine = `臺北市／新北市 <b>${c.tp_ntpc_school_count}</b> 所學校（國小／國中／高中職）${c.nationwide_school_count != null ? `；全國共 <b>${c.nationwide_school_count}</b> 所學校` : ''}`;

  return `
    <nav class="crumb"><a href="#/">首頁查詢</a> › <span>${esc(c.name)}</span></nav>
    <section class="titlebar">
      <h1>${esc(c.name)}</h1>
      <div class="badge-row">${roleBadges(c.roles)}${c.is_school_kitchen ? '' : haccpBadge(p.haccp || c.hygiene?.haccp_factory?.matched || c.hygiene?.haccp_cert?.matched) + fdaBadge(p.fda_id)}${demeritBadge(c.taipei_demerits?.latest, { targetId: 'taipei-demerits-section' })}${c.flag_count > 0 ? `<span class="badge warn">⚠️ ${c.flag_count} 則提醒</span>` : ''}${newsBadge(c.news_count, { targetId: 'news-section' })}<button type="button" class="badge jump-schools" data-jump="served-schools-section" title="點擊跳至供餐／供貨學校清單">🏫 反查供餐／供貨學校（${c.tp_ntpc_school_count} 所）↓</button></div>
      <dl class="kv wide">
        ${kv('統一編號', c.ubn ?? p.ubn)}${kv('食藥署登錄字號', p.fda_id)}${kv('經濟部登記狀態', p.moea_status)}
        ${kv('資本額', p.capital ? `新臺幣 ${p.capital} 元` : null)}${kv('登記地址', trimAddr(p.address))}${kv('負責人', p.representative)}
        ${kv('廚房類型', p.kitchen_type_label)}${kv('營養師', p.nutritionist)}${kv('電話', p.tel)}
      </dl>
      ${p.links?.length ? `<div>${p.links.map((l) => ext(l.url, l.label)).join('　')}</div>` : ''}
    </section>

    <section>
      <h2>透明評分與計分明細</h2>
      <div class="score-grid">${scoreBox}<div>${breakdown || ''}</div></div>
      ${coverage}
    </section>
    ${taipeiDemeritsSection(c)}
    ${c.roles.includes('caterer') ? hygieneSection(c) : ''}

    <section>
      <h2>公開紀錄與標案</h2>
      ${manualVerify}
      ${shared}
      <h3>食安／違規／抽驗紀錄</h3>${recs}
      ${c.roles.includes('caterer') ? `<div id="news-section" class="news-block"><h3>📰 近期食安／團膳相關新聞（近一年，Google News 自動檢索）</h3>
      ${c.news?.length
        ? `<p class="muted">以下為依廠商簡稱與食安／團膳關鍵字自動檢索之近一年新聞（可能含已改善或澄清報導），僅供家長查證參考，不列入機械評分扣分：</p>
          <ul class="timeline">${c.news.map((n) => `<li>
            <div><b>${esc(n.date ?? '日期未知')}</b> <span class="badge plain">${esc(n.source)}</span></div>
            <div>${ext(n.url, n.title)}</div></li>`).join('')}</ul>`
        : '<p class="muted">近一年 Google News 自動檢索未找到標題含本廠商簡稱之食安／團膳相關新聞（仍建議使用上方手動查證連結確認）。</p>'}</div>` : ''}
      <h3>政府午餐標案（政府電子採購網）</h3>${tenders}
    </section>

    <section id="served-schools-section" class="jump-block">
      <div class="h2-row"><h2>反查：供餐／供貨學校清單</h2>
        ${c.kitchen_ids?.length ? '<button class="btn live" id="live-off-btn" type="button">🔄 即時驗證官方供餐學校名單</button>' : ''}</div>
      <div id="live-off-out"></div>
      <div class="callout big"><p>${countLine}</p>
      ${c.coverage_note ? `<p class="muted">${esc(c.coverage_note)}</p>` : ''}</div>
      <div class="filters"><label>縣市 <select id="sv-city"><option>全部</option><option>臺北市</option><option>新北市</option></select></label>
      <label>學制 <select id="sv-level"><option>全部</option><option>國小</option><option>國中</option><option>高中職</option></select></label>
      <label>搜尋學校 <input id="sv-q" type="search" placeholder="學校名稱"/></label></div>
      <div id="sv-list" class="list"></div>
    </section>
    ${agentPromptBox('針對本廠商深度盡職調查', companyPrompt(c, meta), companyMonitorPrompt(c, meta))}`;
}

function mountLiveOffering(c: Company): void {
  const btn = document.getElementById('live-off-btn') as HTMLButtonElement | null;
  const out = document.getElementById('live-off-out') as HTMLElement | null;
  if (!btn || !out || !c.kitchen_ids?.length) return;
  btn.onclick = async () => {
    btn.disabled = true;
    out.innerHTML = '<div class="state">查詢中…</div>';
    try {
      type Off = { SchoolId: number; SchoolName?: string; School?: string };
      const lists = await Promise.all(c.kitchen_ids!.map((k) => fatrace<Off[]>(`/Offering/School/${k}`)));
      const live = new Map<number, string>();
      lists.flat().forEach((o) => live.set(o.SchoolId, o.SchoolName ?? o.School ?? `學校 ${o.SchoolId}`));
      const known = new Set(c.served_schools.map((s) => s.school_id));
      const added = [...live].filter(([id]) => !known.has(id));
      const snap = c.nationwide_school_count;
      out.innerHTML = `<div class="live-badge">🟢 即時抓自 fatraceschool.k12ea.gov.tw｜查詢時間 ${hhmmss()}</div>
        <div class="callout"><p>即時全國供餐學校數：<b>${live.size}</b> 所${snap != null ? `（靜態快照 ${snap} 所）` : ''}</p>
        <p>與靜態快照（臺北市／新北市 ${known.size} 所）相比，新增的臺北／新北以外或快照未收錄學校：<b>${added.length}</b> 所${added.length ? '<br>' + added.slice(0, 60).map(([, n]) => esc(n)).join('、') + (added.length > 60 ? '…' : '') : ''}</p></div>`;
    } catch (e) {
      out.innerHTML = liveError(e);
    } finally {
      btn.disabled = false;
    }
  };
}

function mountCompany(c: Company, section?: string | null): void {
  mountLiveOffering(c);
  bindCopyButtons();
  const scrollToSection = (id: string) => {
    const el = document.getElementById(id);
    if (!el) return;
    el.scrollIntoView({ behavior: 'smooth', block: 'start' });
    el.classList.add('flash');
    setTimeout(() => el.classList.remove('flash'), 1600);
  };
  document.querySelectorAll<HTMLElement>('[data-jump]').forEach((btn) => {
    btn.onclick = () => {
      const id = btn.dataset.jump;
      if (id) scrollToSection(id);
    };
  });
  if (section === 'demerits') setTimeout(() => scrollToSection('taipei-demerits-section'), 80);
  if (section === 'news') setTimeout(() => scrollToSection('news-section'), 80);
  if (section === 'schools') setTimeout(() => scrollToSection('served-schools-section'), 80);
  const cityEl = document.getElementById('sv-city') as HTMLSelectElement;
  const lvEl = document.getElementById('sv-level') as HTMLSelectElement;
  const qEl = document.getElementById('sv-q') as HTMLInputElement;
  const out = document.getElementById('sv-list') as HTMLElement;
  const draw = () => {
    const q = qEl.value.trim();
    const l = c.served_schools.filter((s) =>
      (cityEl.value === '全部' || s.city === cityEl.value)
      && (lvEl.value === '全部' || s.level === lvEl.value)
      && (!q || s.name.includes(q)));
    out.innerHTML = l.length
      ? `<div class="count">共 ${l.length} 所</div>` + l.map((s) => `<a class="card row slim" href="#/school/${s.school_id}">
          <div class="row-main"><div class="row-title">${esc(shortSchool(s.name, s.city, s.district))}</div>
          <div>${cityBadge(s.city, s.district)}${levelBadge(s.level)}<span class="badge plain">${esc(s.role)}</span></div></div>
          <div class="row-side">${s.days != null ? `${s.days} 個供餐日` : ''}</div></a>`).join('')
      : '<div class="state">沒有符合的學校。</div>';
  };
  cityEl.onchange = draw; lvEl.onchange = draw; qEl.oninput = draw; draw();
}

/* ---------- TAIPEI DEMERITS ---------- */
function taipeiDemeritsView(data: TaipeiDemeritsDataset, meta: Meta): string {
  const fetched = data.fetched_at
    ? new Date(data.fetched_at).toLocaleString('zh-TW', { hour12: false })
    : '未知';
  const semOpts = [
    ...data.semesters.map((s) => `<option value="${esc(s.short_label)}">${esc(s.label)}（${s.vendors.length} 家）</option>`),
    `<option value="recent4">近 4 學期平均（近兩年綜合）</option>`,
  ].join('');
  return `
    <nav class="crumb"><a href="#/">首頁查詢</a> › <span>臺北市記點排行</span></nav>
    <section class="titlebar">
      <h1>臺北市午餐團膳廠商平均缺失記點排行</h1>
      <p class="muted">彙整自 ${ext(data.source_url, data.source)} ${LOGIN_BADGE}｜快照擷取時間：${esc(fetched)}（站內全量建置：${esc(fetchedAt(meta))}）</p>
      <div class="callout">
        <p><b>資料說明：</b>臺北市教育局「午餐記點查詢」系統位於校園單一簽入（SSO）後台，無法由 GitHub Actions 自動抓取，本站以本機登入後擷取之公開對照快照呈現（僅含全校平均統計，不含各校通報明細）。</p>
        <p class="muted">評分與排行權重：<b>加權記點 ＝ 平均1校記小點 ＋ 3 × 平均1校記大點</b>；單學期無記點（0.0 / 0.0）代表該學期查無臺北市學校記點紀錄。</p>
      </div>
    </section>
    <section>
      <div class="filters">
        <label>學期 <select id="dem-sem">${semOpts}</select></label>
        <label>排序 <select id="dem-sort">
          <option value="weighted">加權記點 高→低</option>
          <option value="major">記大點 高→低</option>
          <option value="minor">記小點 高→低</option>
          <option value="schools">供餐學校數 高→低</option>
          <option value="score">本站評分 低→高</option>
        </select></label>
        <label>篩選廠商 <input id="dem-q" type="search" placeholder="廠商名稱或統編"/></label>
      </div>
      <div id="dem-meta" class="count"></div>
      <div class="table-wrap"><table class="tbl">
        <thead><tr><th>#</th><th>廠商名稱</th><th class="r">本站評分</th><th class="r">臺北市供餐校數</th><th class="r">平均1校記小點</th><th class="r">平均1校記大點</th><th>更新日期</th></tr></thead>
        <tbody id="dem-body"></tbody>
      </table></div>
    </section>`;
}

function mountTaipeiDemerits(data: TaipeiDemeritsDataset): void {
  const semEl = document.getElementById('dem-sem') as HTMLSelectElement | null;
  const sortEl = document.getElementById('dem-sort') as HTMLSelectElement | null;
  const qEl = document.getElementById('dem-q') as HTMLInputElement | null;
  const metaEl = document.getElementById('dem-meta') as HTMLElement | null;
  const bodyEl = document.getElementById('dem-body') as HTMLElement | null;
  if (!semEl || !sortEl || !qEl || !metaEl || !bodyEl) return;

  type RowItem = {
    name: string;
    company_key: string | null;
    ubn: string | null;
    score: number | null;
    taipei_schools: number;
    minor_avg: number;
    major_avg: number;
    updated_at: string | null;
    sem_count?: number;
  };

  const rowsForSelection = (): { desc: string; rows: RowItem[] } => {
    const val = semEl.value;
    if (val === 'recent4') {
      const sems = data.semesters.slice(0, 4);
      const agg = new Map<string, { item: RowItem; minSum: number; majSum: number; schSum: number; n: number }>();
      for (const s of sems) {
        for (const v of s.vendors) {
          const cur = agg.get(v.name);
          if (!cur) {
            agg.set(v.name, {
              item: { ...v, updated_at: v.updated_at },
              minSum: v.minor_avg,
              majSum: v.major_avg,
              schSum: v.taipei_schools,
              n: 1,
            });
          } else {
            cur.minSum += v.minor_avg;
            cur.majSum += v.major_avg;
            cur.schSum += v.taipei_schools;
            cur.n += 1;
            if (v.updated_at && (!cur.item.updated_at || v.updated_at > cur.item.updated_at)) {
              cur.item.updated_at = v.updated_at;
            }
          }
        }
      }
      const list: RowItem[] = [...agg.values()].map(({ item, minSum, majSum, schSum, n }) => ({
        ...item,
        taipei_schools: Math.round(schSum / n),
        minor_avg: Math.round((minSum / n) * 100) / 100,
        major_avg: Math.round((majSum / n) * 100) / 100,
        sem_count: n,
      }));
      return {
        desc: `近 4 學期平均（${sems.map((s) => s.short_label).join('、')}）共 ${list.length} 家廠商`,
        rows: list,
      };
    }
    const sem = data.semesters.find((s) => s.short_label === val) ?? data.semesters[0];
    if (!sem) return { desc: '無學期資料', rows: [] };
    const nonzero = sem.vendors.filter((v) => v.minor_avg > 0 || v.major_avg > 0).length;
    return {
      desc: `${sem.label}（${sem.start_date ?? '—'} ～ ${sem.end_date ?? '—'}）：共 ${sem.vendors.length} 家廠商，其中 ${nonzero} 家有記點紀錄`,
      rows: sem.vendors.map((v) => ({ ...v })),
    };
  };

  const draw = () => {
    const q = qEl.value.trim().toLowerCase();
    const { desc, rows } = rowsForSelection();
    const filtered = rows.filter((r) => !q || `${r.name}${r.ubn ?? ''}`.toLowerCase().includes(q));
    const sortBy = sortEl.value;
    const w = (r: RowItem) => r.minor_avg + 3 * r.major_avg;
    filtered.sort((a, b) => {
      if (sortBy === 'major') return (b.major_avg - a.major_avg) || (b.minor_avg - a.minor_avg) || (b.taipei_schools - a.taipei_schools);
      if (sortBy === 'minor') return (b.minor_avg - a.minor_avg) || (b.major_avg - a.major_avg) || (b.taipei_schools - a.taipei_schools);
      if (sortBy === 'schools') return (b.taipei_schools - a.taipei_schools) || (w(b) - w(a));
      if (sortBy === 'score') return (a.score ?? 999) - (b.score ?? 999) || (w(b) - w(a));
      return (w(b) - w(a)) || (b.taipei_schools - a.taipei_schools);
    });
    metaEl.textContent = `${desc}${q ? `；符合「${qEl.value.trim()}」共 ${filtered.length} 家` : ''}`;
    bodyEl.innerHTML = filtered.length
      ? filtered.map((r, i) => {
          const nameCell = r.company_key
            ? `<a href="#/company/${encodeURIComponent(r.company_key)}?section=demerits"><b>${esc(r.name)}</b></a>${r.ubn ? ` <span class="muted">(${esc(r.ubn)})</span>` : ''}`
            : `${esc(r.name)} <span class="badge plain">未在雙北近60日供餐名單</span>`;
          const minorCls = r.minor_avg >= 1.0 ? 'demerit-num-high' : '';
          const majorCell = r.major_avg > 0
            ? `<span class="badge demerit-major">${r.major_avg.toFixed(semEl.value === 'recent4' ? 2 : 1)}</span>`
            : r.major_avg.toFixed(semEl.value === 'recent4' ? 2 : 1);
          const minorTxt = r.minor_avg.toFixed(semEl.value === 'recent4' ? 2 : 1);
          return `<tr>
            <td class="muted">${i + 1}</td>
            <td data-l="廠商名稱">${nameCell}${r.sem_count ? ` <span class="muted">(${r.sem_count}學期)</span>` : ''}</td>
            <td class="r" data-l="本站評分">${scorePill(r.score)}</td>
            <td class="r" data-l="臺北市供餐校數">${r.taipei_schools}</td>
            <td class="r ${minorCls}" data-l="平均1校記小點"><b>${minorTxt}</b></td>
            <td class="r" data-l="平均1校記大點">${majorCell}</td>
            <td data-l="更新日期">${esc(r.updated_at ?? '—')}</td>
          </tr>`;
        }).join('')
      : '<tr><td colspan="7" class="muted">沒有符合條件的廠商</td></tr>';
  };
  semEl.onchange = draw;
  sortEl.onchange = draw;
  qEl.oninput = draw;
  draw();
}

/* ---------- ABOUT ---------- */
function aboutView(meta: Meta): string {
  const rows = meta.sources.map((s) => `<tr>
    <td data-l="來源">${esc(s.name)}${isLoginSource(s) ? ` ${LOGIN_BADGE}` : ''}</td>
    <td data-l="狀態"><span class="badge st-${s.status}">${STATUS_LABEL[s.status]}（${esc(s.status)}）</span></td>
    <td class="r" data-l="筆數">${s.record_count}</td>
    <td data-l="說明" class="muted">${esc(s.note)}</td>
    <td>${ext(s.url, '官方網站')}</td></tr>`).join('');
  return `
    <section class="titlebar"><h1>資料來源與計分說明</h1></section>
    <section class="prose">
      <h2>評分如何計算（0–100 分）</h2>
      <p>每間商業登記的團膳廠商或食材供應商，依公開資料機械計算分數，每個項目的得分與依據都會顯示在廠商頁面。</p>
      <ul>
        <li><b>合規與資格（約 40 分）</b>：具有效的食藥署登錄字號、團膳廠商是否填報 HACCP、經濟部公司登記狀態是否正常（核准設立）。</li>
        <li><b>可追溯性（約 30 分）</b>：食材具「三章一Q」（CAS、有機、產銷履歷、食品追溯 QR Code）認證的比率、供應商統一編號有效比率、產地與批號填寫完整度。</li>
        <li><b>公開紀錄訊號（30 分，從滿分扣除）</b>：近 24 個月已核實的違規、扣點、稽查不合格或食藥署不符合規定紀錄會扣分；其中臺北市午餐記點依 <code>min(8, max(0.5, (平均小點 + 3 × 平均大點) × 2.5))</code> 每學期扣分（零記點不扣分）。</li>
      </ul>
      <p>色彩：<span class="pill good">≥ 80 良好</span> <span class="pill mid">60–79 普通</span> <span class="pill bad">&lt; 60 需留意</span> <span class="pill na">校內廚房不評分</span></p>
      <p>學校自立廚房不是商業廠商，<b>不計算分數</b>，僅顯示其食材可追溯資料。</p>

      <h2>資料來源與目前狀態</h2>
      <p class="muted">以下表格由最新一次資料更新即時產生。「無法取得」表示該來源本次沒有資料，<b>不代表廠商沒有紀錄</b>。</p>
      <div class="table-wrap"><table class="tbl"><thead><tr><th>來源</th><th>狀態</th><th class="r">筆數</th><th>說明</th><th>連結</th></tr></thead><tbody>${rows}</tbody></table></div>

      <h2>需手動抓取或無法自動抓取之來源現況</h2>
      <ul>
        <li><b>臺北市午餐記點查詢（eatingright.tp.edu.tw/checkpo）</b>：須透過臺北市校園單一簽入（<code>ldap.tp.edu.tw</code>）登入，GitHub Actions 無法自動取得。本站已納入手動登入後擷取之各學期統計快照，並提供 <code>scripts/fetch_taipei_checkpo.py</code> 於本機更新。</li>
        <li><b>臺北市食品抽驗不合格清冊（data.taipei）</b>：開放資料僅上架至 112–113 年度；114–115 年度最新專案抽驗目前僅公布於臺北市衛生局新聞稿附件（PDF/ODS），尚無結構化 API。</li>
        <li><b>臺北市食藥粧網路地圖（iMAP）</b>：<code>imap.health.gov.taipei</code> 實測無回應（ERR_EMPTY_RESPONSE），目前無法抓取。</li>
        <li><b>新北市食材登錄／食品抽驗（data.ntpc.gov.tw）</b>：<code>foodtracer.health.ntpc.gov.tw</code> 顯示「系統維護暨暫停服務」；新北市開放資料僅為網頁／PDF 索引，無結構化廠商明細與中央餐廚記點開放資料。</li>
      </ul>

      <h2>臺北市與新北市開放資料差異</h2>
      <ul>
        <li><b>臺北市</b>：透過手動 SSO 快照納入「學校午餐記點查詢」7 學期團膳平均記點數據，並納入臺北市資料大平臺的食品抽驗與餐飲衛生分級（GHP）資料。</li>
        <li><b>新北市</b>：缺乏公開的中央餐廚記點彙整與結構化食品抽驗明細，涵蓋度較低。</li>
        <li>兩市的紀錄涵蓋度不同，因此同分的廠商在兩市的「公開紀錄訊號」意義並不完全相同。</li>
        <li>比對方式：優先用統一編號；若僅能以名稱完全比對（或團膳主體名稱比對），頁面會明確標示比對方式，僅供參考。</li>
      </ul>

      <h2>免責聲明</h2>
      <p>本站資料彙整自政府公開紀錄與開放資料，可能有延遲、缺漏或比對錯誤。分數與提醒僅為資訊整理，並非對廠商之法律認定、行政處分或品質保證；如有疑義請以主管機關公告為準。若發現資料錯誤，歡迎向本站維護者回報。</p>
    </section>`;
}

/* ---------- boot ---------- */
window.addEventListener('hashchange', () => { void route(); });
void route();
