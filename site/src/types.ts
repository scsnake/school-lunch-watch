export type SourceStatus = 'ok' | 'partial' | 'unavailable';

export interface Source {
  id: string;
  name: string;
  url: string;
  status: SourceStatus;
  record_count: number;
  note: string;
  requires_login?: boolean;
}

export interface Meta {
  generated_at: string;
  period_start: string;
  period_end: string;
  days: number;
  school_count: number;
  directory_school_count?: number;
  sample_mode?: boolean;
  caterer_count: number;
  supplier_count: number;
  school_kitchen_count?: number;
  flagged_company_count: number;
  ingredient_days?: number;
  sources: Source[];
}

export type Role = 'caterer' | 'supplier' | 'school_kitchen';

export interface DemeritLatest {
  short_label: string;
  label: string;
  taipei_schools: number;
  minor_avg: number;
  major_avg: number;
  updated_at: string | null;
}

export interface DemeritSemesterRow extends DemeritLatest {
  id: number | null;
  academic_year: number;
  semester: number;
  start_date: string | null;
  end_date: string | null;
}

export interface CompanyTaipeiDemerits {
  vendor_name: string;
  match: string;
  fetched_at: string | null;
  latest: DemeritSemesterRow | null;
  semesters: DemeritSemesterRow[];
}

export interface TaipeiDemeritVendor {
  name: string;
  taipei_schools: number;
  minor_avg: number;
  major_avg: number;
  updated_at: string | null;
  company_key: string | null;
  ubn: string | null;
  score: number | null;
  match: string | null;
}

export interface TaipeiDemeritSemester {
  id: number | null;
  academic_year: number;
  semester: number;
  label: string;
  short_label: string;
  start_date: string | null;
  end_date: string | null;
  vendors: TaipeiDemeritVendor[];
}

export interface TaipeiDemeritsDataset {
  source: string;
  source_url: string;
  fetched_at: string | null;
  semesters: TaipeiDemeritSemester[];
}

export interface SchoolIdx {
  school_id: number;
  name: string;
  city: string;
  district: string;
  level?: string; // 國小 | 國中 | 高中職
  kitchen_mode: string; // 團膳 | 自立廚房 | 混合 | 未知
  crawled?: boolean;
  caterers: { key: string; name: string; score: number | null; has_flags: boolean; news_count?: number; demerit_latest?: DemeritLatest | null }[];
  supplier_count: number;
  cert_rate: number | null;
  avg_caterer_score: number | null;
}

export interface CompanyIdx {
  key: string;
  ubn: string | null;
  name: string;
  roles: Role[];
  score: number | null;
  is_school_kitchen: boolean;
  haccp: boolean | null;
  fda_id: string | null;
  moea_status: string | null;
  tp_ntpc_school_count: number;
  nationwide_school_count: number | null;
  flag_count: number;
  news_count?: number;
  cert_rate: number | null;
  demerit_latest?: DemeritLatest | null;
}

export interface Caterer {
  key: string;
  kitchen_id?: number;
  name: string;
  kitchen_type?: string | null;
  kitchen_type_label?: string | null;
  is_school_kitchen: boolean;
  score: number | null;
  has_flags: boolean;
  news_count?: number;
  demerit_latest?: DemeritLatest | null;
  haccp: boolean | null;
  fda_id: string | null;
  serving_days: number;
  first_day?: string | null;
  last_day?: string | null;
  address?: string | null;
}

export interface SchoolSupplier {
  key: string;
  ubn: string | null;
  name: string;
  frequency: number;
  lines: number;
  cert_rate: number | null;
  score: number | null;
  has_flags: boolean;
  via_kitchens?: string[];
}

export interface Menu {
  date: string;
  kitchen_key: string;
  kitchen_name: string;
  calorie: string | null;
  dishes: { name: string; type: string }[];
}

export interface School {
  school_id: number;
  name: string;
  city: string;
  district: string;
  level?: string;
  kitchen_mode: string;
  period_start?: string;
  period_end?: string;
  caterers: Caterer[];
  suppliers: SchoolSupplier[];
  recent_menus: Menu[];
  stats: {
    cert_rate: number | null;
    supplier_ubn_rate?: number | null;
    origin_lot_rate?: number | null;
    ingredient_lines?: number;
    sampled_days?: number;
    supplier_count?: number;
    avg_caterer_score?: number | null;
  };
}

export interface BreakdownRow {
  label: string;
  points: number;
  max_points: number;
  detail: string;
}

export interface CompanyProfile {
  ubn: string | null;
  name: string;
  kitchen_type?: string | null;
  kitchen_type_label?: string | null;
  address: string | null;
  tel?: string | null;
  owner?: string | null;
  nutritionist?: string | null;
  chef?: string | null;
  haccp: boolean | null;
  fda_id: string | null;
  fda_id_valid?: boolean;
  moea_status: string | null;
  capital: string | null;
  representative: string | null;
  manufacturers?: string[];
  links?: { label: string; url: string }[];
}

export interface RecordItem {
  source: string;
  source_name: string;
  kind: string;
  date: string | null;
  title: string;
  url: string | null;
  points?: number;
  match?: string;
  verified?: boolean;
}

export interface Tender {
  title: string;
  type?: string;
  unit_name: string;
  date: string | null;
  job_number?: string;
  url: string | null;
}

export interface SharedLink {
  type: string; // address | representative
  value: string;
  companies: { key: string; name: string }[];
}

export interface ServedSchool {
  school_id: number;
  name: string;
  city: string;
  district: string;
  level?: string;
  role: string;
  days: number | null;
}

export interface Hygiene {
  haccp_factory: { matched: boolean; max_daily_meals?: string | null; category?: string | null; match?: string; source_url?: string };
  haccp_cert: { matched: boolean; cert_no?: string | null; status?: string | null; valid_until?: string | null;
    max_daily_meals?: string | null; manager?: string | null; match?: string };
  tier2_qc: { matched: boolean; category?: string | null; valid_until?: string | null; match?: string };
  ghp_grades: { source: 'tfda_ghp' | 'taipei_ghp'; year: string | null; grade: string; match: string }[];
}

export interface NewsItem {
  title: string;
  source: string;
  date: string | null;
  url: string;
}

export interface Company {
  key: string;
  name: string;
  ubn: string | null;
  roles: Role[];
  is_school_kitchen: boolean;
  score: number | null;
  score_breakdown: BreakdownRow[];
  profile: CompanyProfile;
  kitchen_ids?: number[];
  qualifier?: string | null;
  nutritionist?: string | null;
  chef?: string | null;
  fda_ids?: string[];
  hygiene?: Hygiene | null;
  traceability?: {
    cert_rate: number | null;
    supplier_ubn_rate: number | null;
    origin_lot_rate: number | null;
    ingredient_lines: number;
  };
  flag_count: number;
  news_count?: number;
  news?: NewsItem[];
  taipei_demerits?: CompanyTaipeiDemerits | null;
  records: RecordItem[];
  pcc_tenders: Tender[];
  shared_links: SharedLink[];
  served_schools: ServedSchool[];
  tp_ntpc_school_count: number;
  nationwide_school_count: number | null;
  coverage_note: string | null;
}
