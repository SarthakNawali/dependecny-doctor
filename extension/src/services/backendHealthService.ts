import { BackendHealthSnapshot, BackendServiceHealth } from "../types/analysis";
import { ExtensionConfig } from "../types/configuration";
import { DependencyDoctorError } from "../utils/errors";
import { logger } from "../utils/logger";
import { ApiService } from "./apiService";

export interface LocalHealthResponse {
  status: string;
  service: string;
  version: string;
}

export interface CloudHealthResponse {
  status: string;
  service: string;
  version: string;
  github_app_configured?: boolean;
  oauth_configured?: boolean;
}

function isPlainObject(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

export class BackendHealthService {
  constructor(private readonly api: ApiService) {}

  public async checkAll(config: ExtensionConfig): Promise<BackendHealthSnapshot> {
    const [local, cloud] = await Promise.all([
      this.checkLocal(config.localBackendUrl),
      this.checkCloud(config.cloudBackendUrl),
    ]);
    return { local, cloud };
  }

  public async checkLocal(localUrl: string): Promise<BackendServiceHealth> {
    return this.checkService<LocalHealthResponse>("local", localUrl, (payload) => ({
      service: typeof payload.service === "string" ? payload.service : undefined,
      version: typeof payload.version === "string" ? payload.version : undefined,
    }));
  }

  public async checkCloud(cloudUrl: string): Promise<BackendServiceHealth> {
    return this.checkService<CloudHealthResponse>("cloud", cloudUrl, (payload) => ({
      service: typeof payload.service === "string" ? payload.service : undefined,
      version: typeof payload.version === "string" ? payload.version : undefined,
      githubAppConfigured:
        typeof payload.github_app_configured === "boolean"
          ? payload.github_app_configured
          : undefined,
      oauthConfigured:
        typeof payload.oauth_configured === "boolean"
          ? payload.oauth_configured
          : undefined,
    }));
  }

  private async checkService<T extends { status: string; service?: string; version?: string }>(
    target: "local" | "cloud",
    baseUrl: string,
    extractFields: (payload: Record<string, unknown>) => Partial<BackendServiceHealth>,
  ): Promise<BackendServiceHealth> {
    const checkedAt = new Date().toISOString();
    const endpoint = `${baseUrl.replace(/\/+$/, "")}/health`;
    const startedAt = Date.now();

    try {
      const response = await this.api.getJsonWithMeta<T>({
        baseUrl,
        path: "/health",
        timeoutMs: 4000,
        retries: 0,
      });

      const payload: unknown = response.data;
      if (!isPlainObject(payload) || typeof payload.status !== "string") {
        logger.warn(
          `Health check [${target}] endpoint=${endpoint} http=${response.statusCode} durationMs=${response.durationMs} validation=invalid_payload errorCategory=invalid_response`,
        );
        return {
          state: "error",
          url: baseUrl,
          detail: "Health endpoint returned an invalid payload.",
          checkedAt,
        };
      }

      const normalizedStatus = payload.status.trim().toLowerCase();
      const valid = normalizedStatus === "ok";
      logger.info(
        `Health check [${target}] endpoint=${endpoint} http=${response.statusCode} durationMs=${response.durationMs} validation=${valid ? "valid" : `unexpected_status:${normalizedStatus}`}`,
      );

      if (!valid) {
        return {
          state: "error",
          url: baseUrl,
          detail: `Unexpected health status "${payload.status}".`,
          checkedAt,
        };
      }

      return {
        state: "connected",
        url: baseUrl,
        ...extractFields(payload),
        checkedAt,
      };
    } catch (err) {
      const durationMs = Date.now() - startedAt;
      const category =
        err instanceof DependencyDoctorError ? err.code : "unknown_error";
      const statusPart =
        err instanceof DependencyDoctorError && err.statusCode !== undefined
          ? String(err.statusCode)
          : "none";
      const detail = err instanceof Error ? err.message : "Health check failed";

      logger.warn(
        `Health check [${target}] endpoint=${endpoint} http=${statusPart} durationMs=${durationMs} validation=failed errorCategory=${category}`,
      );

      return {
        state: category === "backend_offline" ? "unavailable" : "error",
        url: baseUrl,
        detail,
        checkedAt,
      };
    }
  }
}
