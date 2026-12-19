export interface GitHubUserInfo {
  id: number;
  login: string;
  name?: string | null;
  email?: string | null;
  avatar_url?: string | null;
  html_url?: string | null;
}

export interface PublicSessionInfo {
  authenticated: boolean;
  user: GitHubUserInfo;
  expires_at: string;
}

export interface AuthStartResponse {
  authorization_url: string;
  state: string;
}

export interface SetupUrlResponse {
  installation_url: string;
}

export interface ExtensionExchangeResponse {
  session_token: string;
  token_type: "bearer";
  expires_at: string;
  user: GitHubUserInfo;
}

export interface InstallationAccount {
  id: number;
  login: string;
  type: string;
  avatar_url?: string | null;
  html_url?: string | null;
}

export interface InstallationInfo {
  id: number;
  app_id?: number | null;
  target_type: string;
  account: InstallationAccount;
  repository_selection: string;
  permissions: Record<string, string>;
  suspended_at?: string | null;
  is_suspended: boolean;
  html_url?: string | null;
}

export interface InstallationsListResponse {
  installations: InstallationInfo[];
  count: number;
  warnings: string[];
}

export interface RepositoryInfo {
  id: number;
  name: string;
  full_name: string;
  owner: string;
  private: boolean;
  default_branch: string;
  description?: string | null;
  language?: string | null;
  html_url: string;
  size_kb?: number | null;
  archived?: boolean;
}

export interface RepositoriesListResponse {
  repositories: RepositoryInfo[];
  count: number;
  warnings: string[];
}

export interface PullRequestAuthor {
  id?: number | null;
  login: string;
  avatar_url?: string | null;
  html_url?: string | null;
  type?: string | null;
}

export interface PullRequestReference {
  ref: string;
  sha: string;
  repo_full_name?: string | null;
  repo_owner?: string | null;
  repo_name?: string | null;
  repo_private?: boolean | null;
}

export interface PullRequestInfo {
  number: number;
  title: string;
  body?: string | null;
  state: string;
  merged?: boolean;
  draft?: boolean;
  author?: PullRequestAuthor | null;
  author_login?: string | null;
  base?: PullRequestReference | null;
  head?: PullRequestReference | null;
  base_ref: string;
  base_sha: string;
  head_ref: string;
  head_sha: string;
  merge_base_sha?: string | null;
  merge_base_resolved?: boolean;
  is_fork?: boolean;
  head_repo_full_name?: string | null;
  base_repo_full_name?: string | null;
  commits_count?: number | null;
  changed_files_count?: number | null;
  additions?: number | null;
  deletions?: number | null;
  html_url?: string | null;
  created_at?: string | null;
  updated_at?: string | null;
  closed_at?: string | null;
  merged_at?: string | null;
  warnings?: string[];
}

export interface PullRequestsListResponse {
  pull_requests: PullRequestInfo[];
  count: number;
  warnings: string[];
}

export interface AnalyzePullRequestRequest {
  installation_id?: number;
  owner: string;
  repository: string;
  pull_request_number: number;
  focus?: string;
  allow_target_base_fallback?: boolean;
}
