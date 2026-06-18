// Shared TypeScript types — mirrors backend Pydantic schemas exactly.

export type PlateStatus = 'VERIFIED' | 'UNVERIFIED' | 'PLATE_UNREADABLE';
export type OperatorStatus = 'PENDING' | 'CONFIRMED' | 'DISMISSED';
export type UserRole = 'viewer' | 'operator' | 'administrator';

export type ViolationType =
  | 'HELMET_NON_COMPLIANCE'
  | 'SEATBELT_NON_COMPLIANCE'
  | 'TRIPLE_RIDING'
  | 'RED_LIGHT_VIOLATION'
  | 'STOP_LINE_VIOLATION'
  | 'WRONG_SIDE_DRIVING'
  | 'ILLEGAL_PARKING';

export interface ViolationRecord {
  id: string;
  frame_id: string;
  camera_id: string | null;
  captured_at: string;
  violation_type: ViolationType;
  confidence_score: number;
  confidence_lower: number | null;
  confidence_upper: number | null;
  severity_score: number | null;
  license_plate_text: string | null;
  plate_status: PlateStatus | null;
  annotated_image_path: string | null;
  annotated_image_hash: string | null;
  xai_justification: string | null;
  xai_overlay_url: string | null;
  raw_metadata: Record<string, unknown> | null;
  operator_status: OperatorStatus | null;
  threshold_at_detection: number | null;
  reviewed_by: string | null;
  reviewed_at: string | null;
  is_gdpr_blurred: boolean | null;
  created_at: string | null;
}

export interface ViolationRecordList {
  items: ViolationRecord[];
  total: number;
  page: number;
  page_size: number;
}

export interface Camera {
  id: string;
  name: string;
  stream_url: string | null;
  latitude: number | null;
  longitude: number | null;
  active: boolean | null;
}

export interface User {
  id: string;
  username: string;
  role: UserRole;
  created_at: string | null;
}

export interface TokenResponse {
  access_token: string;
  refresh_token: string;
  token_type: string;
}

export interface ThresholdConfig {
  id: string;
  violation_type: string;
  threshold: number;
  changed_at: string | null;
}

export interface AggregationResult {
  label: string;
  count: number;
  avg_confidence: number;
}

export interface HeatmapPoint {
  lat: number;
  lng: number;
  count: number;
}

export interface ForecastPoint {
  forecast_hour: string;
  predicted_count: number;
  is_hotspot: boolean;
}

export const SEVERITY_LABEL: Record<number, string> = {
  1: 'Low',
  2: 'Low',
  3: 'Medium',
  4: 'High',
  5: 'Critical',
};

export const SEVERITY_COLOR: Record<number, string> = {
  1: 'bg-green-500',
  2: 'bg-green-500',
  3: 'bg-amber-500',
  4: 'bg-red-500',
  5: 'bg-red-700',
};

export const VIOLATION_LABELS: Record<ViolationType, string> = {
  HELMET_NON_COMPLIANCE: 'No Helmet',
  SEATBELT_NON_COMPLIANCE: 'No Seatbelt',
  TRIPLE_RIDING: 'Triple Riding',
  RED_LIGHT_VIOLATION: 'Red Light',
  STOP_LINE_VIOLATION: 'Stop Line',
  WRONG_SIDE_DRIVING: 'Wrong Side',
  ILLEGAL_PARKING: 'Illegal Parking',
};
