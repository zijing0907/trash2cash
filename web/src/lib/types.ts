// Shapes returned by the API (see api/app/schemas.py)

export interface ClassProb {
  class: string;
  prob: number;
}

export interface Scan {
  id: string;
  created_at: string;
  model_version: string;
  predicted_class: string;
  predicted_bin: string | null;
  confidence: number;
  unsure: boolean;
  zoomed: boolean;
  top3: ClassProb[];
  latency_ms: number;
  /** Bin-level answer: the likeliest bin, its probability, and whether that is below the threshold (null on
   * scans made before it existed). unsure true with bin_unsure false = sure of the bin, not of the item. */
  top_bin?: string | null;
  bin_confidence?: number | null;
  bin_unsure?: boolean | null;
  user_label: string | null;
  photo_donated: boolean;
}

export interface ScanResult extends Scan {
  class_index: number;
  threshold: number;
  crop_box: [number, number, number, number];
  battery_chance?: number;
  /** The item could be a battery: say so, whatever the answer */
  battery_warning?: boolean;
}

/** The bin the app names for a scan without a user label: only when the model was sure of the bin but not
 * of the item (otherwise the item's own bin, or nothing, is shown). */
export function binLevelAnswer(scan: Scan): string | null {
  return !scan.user_label && scan.unsure && scan.bin_unsure === false && scan.top_bin ? scan.top_bin : null;
}

export type Role = "resident" | "operator" | "admin" | "collector" | "reviewer";

export interface User {
  id: number;
  email: string;
  display_name: string;
  role: Role;
  created_at: string;
  member_code: string;
  drop_point_id: number | null;
  /** Notifications about things that happen while away are e-mailed too (Phase 9b, part 3). Absent means off */
  email_notifications?: boolean;
}

export interface ModelInfo {
  key: string;
  run: string;
  version: string;
  class_names: string[];
  img_size: number;
  bins: Record<string, string>;
  threshold: number;
  /** From this battery probability on, the result warns that the item could be a battery */
  battery_warn_at?: number;
  use_tta: boolean;
  gradcam_layer: string;
  metrics: Record<string, number>;
  available_models: string[];
  dataset: string | null;
  quick_run: boolean;
  preprocessing: string | null;
  /** Set when notebook 04 retrained this model from reviewed photos */
  retrained?: Retrained | null;
}

/** What notebook 04 records about a retrained model */
export interface Retrained {
  date: string;
  base_version: string;
  photos: number;
  val_photos: number;
  replay_photos: number;
  epochs: number;
  by_class?: Record<string, number>;
  val_macro_f1_before?: number;
  val_macro_f1_after?: number;
}

export interface ScanPage {
  items: Scan[];
  next_before: string | null;
}

export interface ScanSummary {
  total: number;
  labelled: number;
  by_bin: { bin: string; count: number }[];
}

// ---- Milestone 3: points, rewards, deposits

export interface Stream {
  key: string;
  name: string;
  points_per_kg: number;
  price_sen_per_kg: number;
}

export interface DropPoint {
  id: number;
  name: string;
  address: string;
  lat: number;
  lng: number;
  is_demo: boolean;
  streams: string[];
}

export interface Card {
  display_name: string;
  member_code: string;
  balance: number;
  /** Points earned from weighed items in the last 7 days (optional: an API before Phase 10 has none) */
  week_points?: number;
}

/** A resident's own impact (Phase 9b), from weighed deposits only */
export interface Milestone {
  key: string;
  title: string;
  detail: string;
  /** What the goal counts */
  kind: "deposits" | "grams" | "bins";
  goal: number;
  /** Progress towards the goal, capped at the goal */
  current: number;
  reached_at: string | null;
}

export interface Impact {
  weight_g: number;
  deposits: number;
  first_at: string | null;
  /** Heaviest first */
  streams: { stream_key: string; stream_name: string; weight_g: number }[];
  milestones: Milestone[];
}

export interface Line {
  stream_key: string;
  weight_g: number;
  points: number;
}

export interface LedgerItem {
  id: number;
  delta: number;
  reason: "deposit" | "redemption" | "adjustment";
  created_at: string;
  point_name: string | null;
  lines: Line[];
  reward_name: string | null;
}

export interface PointsPage {
  balance: number;
  items: LedgerItem[];
  next_before: number | null;
}

export interface Reward {
  id: number;
  name: string;
  description: string;
  cost_points: number;
  stock: number | null;
  active: boolean;
  is_demo: boolean;
}

export interface Redemption {
  id: string;
  reward_name: string;
  cost_points: number;
  code: string;
  created_at: string;
  used_at: string | null;
}

export interface Voucher extends Redemption {
  member_name: string;
  member_code: string;
}

export interface DropPointAdmin {
  id: number;
  name: string;
  address: string;
  lat: number;
  lng: number;
  active: boolean;
  is_demo: boolean;
  bins: { container_id: number; stream_key: string; capacity_kg: number }[];
}

export interface ResidentLookup {
  display_name: string;
  member_code: string;
  balance: number;
}

export interface DepositOut {
  id: string;
  created_at: string;
  points: number;
  resident_name: string;
  member_code: string;
  point_name: string;
  lines: Line[];
  balance_after: number | null;
}

// ---- Milestone 4: the admin board

export type BinStatus = "due" | "soon" | "later" | "idle";

export interface BoardBin {
  container_id: number;
  stream_key: string;
  stream_name: string;
  capacity_kg: number;
  fill_kg: number;
  fill_ratio: number;
  rate_kg_per_day: number;
  full_on: string | null;
  pickup_on: string | null;
  status: BinStatus;
  last_pickup_at: string | null;
  last_deposit_at?: string | null;
  est_fill_kg?: number;
  correction?: Correction | null;
  due_because?: "forecast" | "reports" | null;
  reports?: (BinReports & { photo_ids: number[] }) | null;
}

/** Phase 6: what collectors' scales showed at this bin against what was weighed in */
export interface Correction {
  factor: number;
  pickups: number;
  measured_kg: number;
  weighed_kg: number;
}

/** Phase 6: reports from the public that still count (since the bin was emptied, last 24 hours) */
export interface BinReports {
  /** Different people */
  count: number;
  last_at: string;
  overflowing: boolean;
  /** Enough people: the bin is due */
  confirmed: boolean;
  /** The signed-in person reported it */
  mine: boolean;
}

/** The open or taken job at a point, if any (Phase 4) */
export interface ActiveJob {
  id: number;
  status: JobStatus;
  collector: string | null;
}

export interface BoardPoint {
  id: number;
  name: string;
  address: string;
  is_demo: boolean;
  status: BinStatus;
  next_pickup_on: string | null;
  bins: BoardBin[];
  job?: ActiveJob | null;
}

export interface Board {
  today: string;
  is_demo: boolean;
  points: BoardPoint[];
  run: {
    stops: {
      point_id: number;
      name: string;
      km_from_previous: number;
      bins: string[];
      job?: ActiveJob | null;
    }[];
    total_km: number;
  };
  month: {
    from: string;
    kg_by_stream: { stream_key: string; stream_name: string; kg: number }[];
    kg_total: number;
    value_sen: number;
    deposits: number;
    residents: number;
    points_issued: number;
    points_redeemed: number;
  };
}

export interface Staff {
  id: number;
  email: string;
  display_name: string;
  role: Role;
  drop_point_id: number | null;
}

// ---- Phase 4: the public map and pickup jobs

export interface MapBin {
  stream_key: string;
  stream_name: string;
  capacity_kg: number;
  /** The sum of weighed drop-offs since the bin was last emptied */
  fill_kg: number;
  /** fill_kg scaled by the correction (the same without one). Phase 6 fields are optional: an older API has none */
  est_fill_kg?: number;
  fill_ratio: number;
  correction?: Correction | null;
  due_because?: "forecast" | "reports" | null;
  reports?: BinReports | null;
  rate_kg_per_day: number;
  full_on: string | null;
  status: BinStatus;
  last_deposit_at: string | null;
  emptied_at: string | null;
}

export interface MapPoint {
  id: number;
  name: string;
  address: string;
  lat: number;
  lng: number;
  is_demo: boolean;
  status: BinStatus;
  bins: MapBin[];
}

export interface DropOffMap {
  generated_at: string;
  points: MapPoint[];
}

export type JobStatus = "open" | "taken" | "done" | "cancelled";

export interface JobItem {
  id: number;
  container_id: number;
  stream_key: string;
  stream_name: string;
  capacity_kg: number;
  /** The board's fill when the job was offered */
  expected_kg: number;
  state: "to_do" | "collected" | "skipped";
  /** What the truck's scale said */
  collected_kg: number | null;
  /** What the weighed drop-offs added up to when it was collected */
  weighed_in_kg: number | null;
  pickup_id: number | null;
  has_photo: boolean;
  skipped_reason: string | null;
  finished_at: string | null;
}

export interface Job {
  id: number;
  status: JobStatus;
  point: { id: number; name: string; address: string; lat: number; lng: number; is_demo: boolean };
  created_at: string;
  taken_at: string | null;
  finished_at: string | null;
  collector: { id: number; name: string } | null;
  items: JobItem[];
}

export interface CollectorJobs {
  open: Job[];
  mine: Job[];
  done: Job[];
}

// ---- Phase 6b: home pickups

export type HomeStatus = "requested" | "taken" | "done" | "missed" | "cancelled";
export type Slot = "morning" | "afternoon" | "evening";

export interface HomePickup {
  id: number;
  status: HomeStatus;
  streams: string[];
  rough_kg: number;
  day: string;
  slot: Slot;
  created_at: string;
  taken_at: string | null;
  finished_at: string | null;
  collector: { id: number; name: string } | null;
  missed_reason: string | null;
  /** What the collector weighed at the door */
  weighed: { stream_key: string; weight_g: number }[];
  points: number | null;
  /** The position rounded to about a kilometre: all a collector sees before taking it */
  area: [number, number];
  // Only for the resident, admins and the collector who took it
  address?: string;
  lat?: number;
  lng?: number;
  note?: string;
  resident?: { name: string };
  has_photo?: boolean;
}

export interface CollectorHomePickups {
  open: HomePickup[];
  mine: HomePickup[];
  done: HomePickup[];
}

// ---- Phase 7: the community page

export interface Community {
  today: string;
  is_demo: boolean;
  month: {
    from: string;
    kg_total: number;
    deposits: number;
    residents: number;
    home_kg: number;
    home_kg_last_month: number;
  };
  /** Oldest first; the last one is the week so far */
  weeks: { from: string; kg: number; partial: boolean }[];
  places: { id: number; name: string; kg_month: number; kg_last_month: number }[];
  streams: { stream_key: string; stream_name: string; kg_month: number }[];
}

export interface Confusion {
  point_id: number | null;
  days: number;
  /** A row needs this many different people */
  min_people: number;
  people: number;
  scans: number;
  is_demo: boolean;
  asked: { item: string; people: number; scans: number }[];
  disagreements: { model_said: string; people_said: string; people: number; scans: number }[];
  /** Rows with too few people to show */
  hidden: number;
  unknown: { people: number; scans: number } | null;
}

// ---- Phase 5: reviewing donated photos

export type ReviewFlag =
  | "group_disagrees"
  | "contradicts_sure_model"
  | "low_trust"
  | "no_label"
  | "new_account"
  | "something_else";

export interface ReviewItem {
  scan_id: string;
  created_at: string;
  predicted_class: string;
  confidence: number;
  unsure: boolean;
  user_label: string | null;
  model_version: string;
  is_demo: boolean;
  flags: ReviewFlag[];
  priority: number;
  author: { guest: boolean; reviewed: number; trust: number | null; trusted: boolean };
  /** Near-identical photos, and their weighted vote */
  group: {
    size: number;
    majority: string | null;
    /** Weighted: a checked label counts 3, an unchecked one its author's trust */
    votes: Record<string, number>;
    /** How many photos carry each label */
    said: Record<string, number>;
    /** How many of them a reviewer has checked */
    checked: number;
    holdout: boolean;
  };
}

/** What a review saved: a "relabel" to the person's own label is saved as accepted */
export interface ReviewDone {
  scan_id: string;
  status: "accepted" | "relabelled" | "rejected";
  label: string | null;
}

export interface ReviewStats {
  donated: number;
  waiting: number;
  accepted: number;
  relabelled: number;
  rejected: number;
  trusted_people: number;
  ready_by_class: Record<string, number>;
  holdout_groups: number;
  groups: number;
}

export interface ReviewQueue {
  stats: ReviewStats;
  items: ReviewItem[];
  waiting: number;
}

// ---- Testing a retrained model (Phase 5b) ----

export interface CandidateInfo {
  present: boolean;
  problem: string | null;
  run?: string | null;
  version?: string | null;
  same_classes?: boolean | null;
  same_file?: boolean | null;
  retrained?: Retrained | null;
  quick_run?: boolean;
}

export interface ModelScores {
  accuracy: number;
  macro_f1: number;
  bin_accuracy: number;
  recall: Record<string, number>;
}

export type GateRule =
  | { rule: "photos"; ok: boolean; found: number; need: number }
  | { rule: "macro_f1"; ok: boolean; current: number; candidate: number; need: number }
  | { rule: "accuracy" | "bin_accuracy"; ok: boolean; current: number; candidate: number }
  | {
      rule: "classes";
      ok: boolean;
      judged: string[];
      dropped: { class: string; photos: number; current: number; candidate: number }[];
      need: number;
      too_few: string[];
      min_photos: number;
    }
  | { rule: "full_run"; ok: boolean };

export type Verdict = "pass" | "fail" | "not_enough";

export interface ModelCheckSummary {
  id: number;
  created_at: string;
  by: string | null;
  current_version: string;
  candidate_version: string;
  photos: number;
  verdict: Verdict;
}

export interface ModelCheck extends ModelCheckSummary {
  report: {
    current: ModelScores;
    candidate: ModelScores;
    support: Record<string, number>;
    rules: GateRule[];
    unreadable: number;
    fixed: number;
    broken: number;
    changed: { scan_id: string; label: string; current: string; candidate: string; fixed: boolean }[];
    candidate_info: { run?: string | null; retrained?: Retrained | null; quick_run?: boolean; same_file?: boolean };
  };
}

export interface ModelOverview {
  current: { version: string; run: string; metrics: Record<string, number> };
  candidate: CandidateInfo;
  holdout: { photos: number; by_class: Record<string, number>; skipped: Record<string, number> };
  rule: { min_photos: number; min_gain: number; min_class_photos: number; max_class_drop: number };
  checks: ModelCheckSummary[];
}

/** Recycling certificates (Phase 9b, part 2). Every figure comes from the server, from weighed deposits only. */
export type CertificatePeriod = "all" | "year" | "month" | "custom";
export type CertificateLevel = "participation" | "achievement" | "champion";

export interface CertificatePreview {
  eligible: boolean;
  level: CertificateLevel | null;
  level_title: string | null;
  next_level: {
    level: CertificateLevel;
    title: string;
    grams_to_go: number | null;
  } | null;
  period: CertificatePeriod;
  period_label: string;
  /** Local days, both included (YYYY-MM-DD) */
  period_from: string;
  period_to: string;
  weight_g: number;
  deposits: number;
  streams: { stream_key: string; stream_name: string; weight_g: number }[];
}

/** What the public check page shows: only what is printed on the certificate */
export interface CertificatePublic {
  status: "valid" | "revoked";
  issuer: string;
  code: string;
  level: CertificateLevel;
  level_title: string;
  name: string;
  name_note: string;
  period_label: string;
  period_from: string;
  period_to: string;
  weight_g: number;
  deposits: number;
  streams: { stream_key: string; stream_name: string; weight_g: number }[];
  issued_at: string;
  revoked_at: string | null;
  statement: string;
}

export interface Certificate extends CertificatePublic {
  check_url: string;
  hidden: boolean;
  revoke_requested_at: string | null;
  revoke_reason: string | null;
}

export interface CertificateAdmin {
  code: string;
  level: CertificateLevel;
  level_title: string;
  name: string;
  owner_email: string;
  period_label: string;
  period_from: string;
  period_to: string;
  weight_g: number;
  deposits: number;
  issued_at: string;
  status: "valid" | "revoked";
  revoke_requested_at: string | null;
  revoke_request_reason: string | null;
  revoked_at: string | null;
  revoked_by: string | null;
  revoke_reason: string | null;
}

// ---- Phase 9b, part 3: notifications ---------------------------------------------------------------------------

export type NotificationKind =
  | "deposit"
  | "milestone"
  | "pickup_taken"
  | "pickup_released"
  | "pickup_done"
  | "pickup_missed"
  | "certificate_revoked"
  | "revoke_declined"
  | "new_job"
  | "new_home_pickup"
  | "job_withdrawn"
  | "revoke_requested";

export interface AppNotification {
  id: number;
  kind: NotificationKind;
  title: string;
  body: string;
  /** The page in the app it is about, e.g. /pickup */
  link: string;
  created_at: string;
  read_at: string | null;
}

export interface NotificationPage {
  items: AppNotification[];
  unread: number;
  next_before: number | null;
}

export interface Unread {
  unread: number;
  latest: AppNotification | null;
}
