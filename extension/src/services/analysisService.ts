import { adaptAnalysisResponse } from "../adapters/analysisAdapter";
import { AnalysisViewModel, BackendAnalysisResponse } from "../types/analysis";
import { ExtensionConfig } from "../types/configuration";
import { AnalyzePullRequestRequest } from "../types/github";
import { DependencyDoctorError } from "../utils/errors";
import { ApiService } from "./apiService";
import { AuthenticationService } from "./authenticationService";

export class AnalysisService {
  constructor(
    private readonly api: ApiService,
    private readonly auth: AuthenticationService,
    private readonly confirmRemoteAuth?: (origin: string) => Promise<boolean>,
  ) {}

  public async analyzeLocal(
    config: ExtensionConfig,
    repositoryPath: string,
    signal?: AbortSignal,
  ): Promise<AnalysisViewModel> {
    const endpoint = config.enableAIDiagnosis ? "/agent/diagnose" : "/analyze/local";
    const raw = await this.api.postJson<BackendAnalysisResponse>({
      baseUrl: config.localBackendUrl,
      path: endpoint,
      body: { repository_path: repositoryPath },
      timeoutMs: config.requestTimeoutMs,
      signal,
    });

    this.validateAnalysisResponse(raw);
    return adaptAnalysisResponse(raw, { repositoryRoot: repositoryPath });
  }

  public async analyzePullRequest(
    config: ExtensionConfig,
    request: AnalyzePullRequestRequest,
    meta: { repositoryHtmlUrl?: string; pullRequestTitle?: string },
    signal?: AbortSignal,
  ): Promise<AnalysisViewModel> {
    const token = await this.auth.getSessionToken();
    if (!token) {
      throw new DependencyDoctorError(
        "authentication_error",
        "GitHub account is not connected. Connect GitHub before analyzing a pull request.",
        { statusCode: 401 },
      );
    }

    const endpoint = config.enableAIDiagnosis ? "/agent/diagnose" : "/github/analyze";
    const raw = await this.api.postJson<BackendAnalysisResponse>({
      baseUrl: config.cloudBackendUrl,
      path: endpoint,
      bearerToken: token,
      body: request,
      timeoutMs: config.requestTimeoutMs,
      signal,
      confirmRemoteAuth: this.confirmRemoteAuth,
    });

    this.validateAnalysisResponse(raw);
    return adaptAnalysisResponse(raw, meta);
  }

  private validateAnalysisResponse(raw: unknown): asserts raw is BackendAnalysisResponse {
    if (typeof raw !== "object" || raw === null) {
      throw new DependencyDoctorError("invalid_response", "Analysis backend returned an empty response.");
    }
    const candidate = raw as Partial<BackendAnalysisResponse>;
    if (!candidate.graph || !candidate.analysis || !Array.isArray(candidate.graph.nodes)) {
      throw new DependencyDoctorError(
        "invalid_response",
        "Analysis response is missing required graph or analysis report fields.",
      );
    }
  }
}
