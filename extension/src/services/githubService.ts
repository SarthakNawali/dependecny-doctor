import { ExtensionConfig } from "../types/configuration";
import {
  InstallationsListResponse,
  InstallationInfo,
  PullRequestInfo,
  PullRequestsListResponse,
  RepositoriesListResponse,
  RepositoryInfo,
  SetupUrlResponse,
} from "../types/github";
import { DependencyDoctorError } from "../utils/errors";
import { ApiService } from "./apiService";
import { AuthenticationService } from "./authenticationService";

export class GithubService {
  constructor(
    private readonly api: ApiService,
    private readonly auth: AuthenticationService,
    private readonly confirmRemoteAuth?: (origin: string) => Promise<boolean>,
  ) {}

  private async requireToken(): Promise<string> {
    const token = await this.auth.getSessionToken();
    if (!token) {
      throw new DependencyDoctorError(
        "authentication_error",
        "GitHub account is not connected. Click Connect GitHub first.",
        { statusCode: 401 },
      );
    }
    return token;
  }

  public async listInstallations(config: ExtensionConfig): Promise<InstallationInfo[]> {
    const token = await this.requireToken();
    const res = await this.api.getJson<InstallationsListResponse>({
      baseUrl: config.cloudBackendUrl,
      path: "/github/installations",
      bearerToken: token,
      timeoutMs: config.requestTimeoutMs,
      retries: 1,
      confirmRemoteAuth: this.confirmRemoteAuth,
    });
    return res.installations;
  }

  public async listRepositories(
    config: ExtensionConfig,
    signal?: AbortSignal,
  ): Promise<{ repositories: RepositoryInfo[]; warnings: string[] }> {
    const token = await this.requireToken();
    const res = await this.api.getJson<RepositoriesListResponse>({
      baseUrl: config.cloudBackendUrl,
      path: "/github/repositories",
      bearerToken: token,
      timeoutMs: config.requestTimeoutMs,
      signal,
      retries: 1,
      confirmRemoteAuth: this.confirmRemoteAuth,
    });
    return { repositories: res.repositories, warnings: res.warnings };
  }

  public async listPullRequests(
    config: ExtensionConfig,
    owner: string,
    repo: string,
    state: "open" | "closed" | "all" = "open",
    signal?: AbortSignal,
  ): Promise<{ pullRequests: PullRequestInfo[]; warnings: string[] }> {
    const token = await this.requireToken();
    const res = await this.api.getJson<PullRequestsListResponse>({
      baseUrl: config.cloudBackendUrl,
      path: `/github/repositories/${encodeURIComponent(owner)}/${encodeURIComponent(repo)}/pulls?state=${state}`,
      bearerToken: token,
      timeoutMs: config.requestTimeoutMs,
      signal,
      retries: 1,
      confirmRemoteAuth: this.confirmRemoteAuth,
    });
    return { pullRequests: res.pull_requests, warnings: res.warnings };
  }

  public async getPullRequest(
    config: ExtensionConfig,
    owner: string,
    repo: string,
    number: number,
    signal?: AbortSignal,
  ): Promise<PullRequestInfo> {
    const token = await this.requireToken();
    return this.api.getJson<PullRequestInfo>({
      baseUrl: config.cloudBackendUrl,
      path: `/github/repositories/${encodeURIComponent(owner)}/${encodeURIComponent(repo)}/pulls/${number}`,
      bearerToken: token,
      timeoutMs: config.requestTimeoutMs,
      signal,
      retries: 1,
      confirmRemoteAuth: this.confirmRemoteAuth,
    });
  }

  public async getInstallationSetupUrl(config: ExtensionConfig): Promise<string> {
    const res = await this.api.getJson<SetupUrlResponse>({
      baseUrl: config.cloudBackendUrl,
      path: "/auth/github/setup",
      timeoutMs: 10_000,
      retries: 0,
    });
    return res.installation_url;
  }
}
