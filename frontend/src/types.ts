export type Environment = {
  id: string;
  name: string;
  slug: string;
  kind: "development" | "staging" | "production";
  description: string;
  component_count: number;
  operation_count: number;
};

export type Component = {
  id: string;
  name: string;
  description: string;
  type: string;
  status: string;
  criticality: string;
  owner: string;
  tags: string[];
  cost_per_month?: number;
  on_call_team?: string;
  escalation?: string;
  business_impact?: string;
  slo_target?: number;
  environment_id: string;
  created_at: string;
  updated_at: string;
  depends_on_count?: number;
  depended_on_by_count?: number;
  is_operation?: boolean;
};

export type Dependency = {
  id: string;
  source_id: string;
  source_name: string;
  target_id: string;
  target_name: string;
  group_key: string;
  policy: string;
  threshold: number;
  description: string;
  importance: string;
  fallback_exists: boolean;
};

export type Workspace = {
  workspace: {
    id: string;
    name: string;
    slug: string;
    description: string;
    is_demo: boolean;
    created_at?: string;
  };
  environments: Environment[];
  default_environment_id: string;
  totals: Record<string, number>;
  recent_simulations: any[];
  critical_components: Component[];
  settings: Record<string, any>;
};

export type SimulationResult = {
  simulation_id?: string;
  scenario_name: string;
  scenario_description?: string;
  impact: { classification: string; rule: string; factors: any[] };
  counts: {
    total_components: number;
    affected_components: number;
    failed_components: number;
    degraded_components: number;
    unaffected_components: number;
    directly_affected: number;
    indirectly_affected: number;
    critical_affected: number;
    business_operations: number;
    affected_operations: number;
    max_depth: number;
  };
  components: any[];
  operations: any[];
  affected_components: any[];
  propagation_paths: any[];
  preserved_alternatives: any[];
  initial_conditions: any[];
  assumptions: string[];
  validation_warnings: any[];
  result_hash: string;
  graph_version: string;
  environment?: string;
  environment_id?: string;
  started_at?: string;
  duration_ms?: number;
  engine_version?: string;
  recovered_components?: any[];
};

export type SimulationRun = {
  id: string;
  name: string;
  scenario_id?: string;
  impact: string;
  affected_components: number;
  affected_operations: number;
  graph_version: string;
  environment?: string;
  engine_version?: string;
  created_at: string;
  result_hash: string;
  result?: SimulationResult;
  description?: string;
  initial_states?: any[];
  graph_snapshot?: any;
};

export type Scenario = {
  id: string;
  name: string;
  description: string;
  environment_id: string | null;
  environment_name?: string | null;
  initial_states: any[];
  resolved_components: any[];
  is_demo: boolean;
  created_at: string;
  last_run?: SimulationRun | null;
};

export type Finding = {
  id: string;
  kind: string;
  severity: "critical" | "high" | "medium" | "low";
  component_id?: string | null;
  component_name?: string | null;
  title: string;
  detail: Record<string, any>;
};

export type Report = {
  id: string;
  title: string;
  summary: string;
  created_at: string;
  impact?: string;
  report_type?: string;
  content: any;
};
