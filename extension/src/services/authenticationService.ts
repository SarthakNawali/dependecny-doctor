import * as crypto from "crypto";
import * as http from "http";
import * as vscode from "vscode";
import { AuthState } from "../types/analysis";
import { ExtensionConfig } from "../types/configuration";
import {
  AuthStartResponse,
  ExtensionExchangeResponse,
  PublicSessionInfo,
} from "../types/github";
import { SECRET_SESSION_TOKEN_KEY } from "../utils/constants";
import { DependencyDoctorError } from "../utils/errors";
import { logger } from "../utils/logger";
import { ApiService } from "./apiService";

function generatePkcePair(): { verifier: string; challenge: string } {
  const verifier = crypto.randomBytes(32).toString("base64url");
  const challenge = crypto.createHash("sha256").update(verifier, "utf8").digest("base64url");
  return { verifier, challenge };
}

function escapeHtml(text: string): string {
  return text
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function renderCallbackPage(title: string, message: string, isError: boolean): string {
  const accent = isError ? "#f87171" : "#22c55e";
  return `<!DOCTYPE html>
<html lang="en">
<head><meta charset="utf-8"><title>${escapeHtml(title)}</title>
<style>
  body { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; background: #0f172a; color: #e2e8f0; display: flex; align-items: center; justify-content: center; height: 100vh; margin: 0; }
  .card { max-width: 440px; padding: 28px; border-radius: 12px; background: #1e293b; border: 1px solid ${accent}; text-align: center; }
  h1 { margin-top: 0; font-size: 20px; color: ${accent}; }
  p { color: #cbd5e1; line-height: 1.5; }
</style></head>
<body><div class="card"><h1>${escapeHtml(title)}</h1><p>${escapeHtml(message)}</p></div></body>
</html>`;
}

export class AuthenticationService implements vscode.UriHandler, vscode.Disposable {
  private activeCallbackServer: http.Server | null = null;
  private activeLoginReject: ((reason?: unknown) => void) | null = null;
  private pendingUriCallback: {
    verifier: string;
    config: ExtensionConfig;
    resolve: (state: AuthState) => void;
    reject: (err: unknown) => void;
  } | null = null;

  constructor(
    private readonly secrets: vscode.SecretStorage,
    private readonly api: ApiService,
    private readonly confirmRemoteAuth?: (origin: string) => Promise<boolean>,
  ) {}

  public dispose(): void {
    this.cleanupPendingAuth("Authentication cancelled.");
  }

  public async getSessionToken(): Promise<string | undefined> {
    return this.secrets.get(SECRET_SESSION_TOKEN_KEY);
  }

  public async restoreSession(config: ExtensionConfig): Promise<AuthState> {
    const token = await this.getSessionToken();
    if (!token) {
      return { status: "signed_out" };
    }

    try {
      const info = await this.api.getJson<PublicSessionInfo>({
        baseUrl: config.cloudBackendUrl,
        path: "/auth/me",
        bearerToken: token,
        timeoutMs: 8000,
        retries: 0,
        confirmRemoteAuth: this.confirmRemoteAuth,
      });

      if (!info.authenticated) {
        await this.clearStoredToken();
        return { status: "signed_out" };
      }

      return {
        status: "authenticated",
        user: info.user,
        expiresAt: info.expires_at,
      };
    } catch (err) {
      if (err instanceof DependencyDoctorError && err.statusCode === 401) {
        await this.clearStoredToken();
        return { status: "signed_out" };
      }
      logger.warn(`Unable to verify existing GitHub session: ${err instanceof Error ? err.message : String(err)}`);
      return { status: "signed_out" };
    }
  }

  public async connectGithub(config: ExtensionConfig): Promise<AuthState> {
    this.cleanupPendingAuth("Replaced by a newer sign-in attempt.");
    const { verifier, challenge } = generatePkcePair();

    return new Promise<AuthState>((resolve, reject) => {
      const server = http.createServer();
      this.activeCallbackServer = server;
      this.activeLoginReject = reject;

      let settled = false;
      const finishResolve = (state: AuthState): void => {
        if (settled) {
          return;
        }
        settled = true;
        this.cleanupPendingAuth();
        resolve(state);
      };
      const finishReject = (err: unknown): void => {
        if (settled) {
          return;
        }
        settled = true;
        this.cleanupPendingAuth();
        reject(err);
      };

      const timeoutHandle = setTimeout(() => {
        finishReject(
          new DependencyDoctorError(
            "oauth_timeout",
            "GitHub sign-in timed out before completing in the browser.",
          ),
        );
      }, 180_000);

      server.on("close", () => clearTimeout(timeoutHandle));

      server.on("request", (req, res) => {
        void (async () => {
          const reqUrl = new URL(req.url || "/", "http://127.0.0.1");
          if (reqUrl.pathname !== "/callback") {
            res.writeHead(404);
            res.end("Not Found");
            return;
          }

          const oauthError = reqUrl.searchParams.get("error");
          const code = reqUrl.searchParams.get("code");

          if (oauthError) {
            const desc = reqUrl.searchParams.get("error_description") || oauthError;
            res.writeHead(400, { "Content-Type": "text/html; charset=utf-8" });
            res.end(renderCallbackPage("GitHub Sign-In Failed", desc, true));
            finishReject(new DependencyDoctorError("oauth_denied", desc));
            return;
          }

          if (!code) {
            res.writeHead(400, { "Content-Type": "text/html; charset=utf-8" });
            res.end(
              renderCallbackPage(
                "Invalid Callback",
                "No authorization handoff code was received from Dependency Doctor.",
                true,
              ),
            );
            finishReject(new DependencyDoctorError("oauth_error", "Missing handoff code."));
            return;
          }

          try {
            const state = await this.exchangeHandoffCode(config, code, verifier);
            res.writeHead(200, { "Content-Type": "text/html; charset=utf-8" });
            res.end(
              renderCallbackPage(
                "GitHub Connected",
                `Signed in as @${state.user?.login ?? "user"}. You can close this tab and return to VS Code.`,
                false,
              ),
            );
            finishResolve(state);
          } catch (err) {
            const msg = err instanceof Error ? err.message : "Failed to complete authentication.";
            res.writeHead(500, { "Content-Type": "text/html; charset=utf-8" });
            res.end(renderCallbackPage("Authentication Exchange Failed", msg, true));
            finishReject(err);
          }
        })();
      });

      server.listen(0, "127.0.0.1", () => {
        void (async () => {
          try {
            const address = server.address();
            if (!address || typeof address === "string") {
              throw new DependencyDoctorError("oauth_error", "Failed to bind local OAuth callback port.");
            }
            const redirectUri = `http://127.0.0.1:${address.port}/callback`;
            this.pendingUriCallback = { verifier, config, resolve: finishResolve, reject: finishReject };

            const query = new URLSearchParams({
              client: "vscode",
              redirect_uri: redirectUri,
              code_challenge: challenge,
            });

            const start = await this.api.getJson<AuthStartResponse>({
              baseUrl: config.cloudBackendUrl,
              path: `/auth/github?${query.toString()}`,
              timeoutMs: 10_000,
              retries: 0,
            });

            const authUrl = new URL(start.authorization_url);
            if (authUrl.protocol !== "https:" && authUrl.hostname !== "github.com") {
              throw new DependencyDoctorError(
                "oauth_error",
                "Backend returned an untrusted authorization URL.",
              );
            }

            logger.info("Opening GitHub authorization page in external browser.");
            const opened = await vscode.env.openExternal(vscode.Uri.parse(start.authorization_url));
            if (!opened) {
              throw new DependencyDoctorError(
                "oauth_error",
                "Could not open the external browser for GitHub authorization.",
              );
            }
          } catch (err) {
            finishReject(err);
          }
        })();
      });

      server.on("error", (err) => {
        finishReject(
          new DependencyDoctorError("oauth_error", "Failed to start local OAuth listener.", {
            cause: err,
          }),
        );
      });
    });
  }

  public async handleUri(uri: vscode.Uri): Promise<void> {
    if (uri.path !== "/auth-callback" || !this.pendingUriCallback) {
      return;
    }
    const pending = this.pendingUriCallback;
    const params = new URLSearchParams(uri.query);
    const code = params.get("code");
    const oauthError = params.get("error");
    if (oauthError) {
      pending.reject(new DependencyDoctorError("oauth_denied", oauthError));
      return;
    }
    if (!code) {
      pending.reject(new DependencyDoctorError("oauth_error", "URI callback did not include a handoff code."));
      return;
    }
    try {
      const state = await this.exchangeHandoffCode(pending.config, code, pending.verifier);
      pending.resolve(state);
    } catch (err) {
      pending.reject(err);
    }
  }

  public async disconnectGithub(config: ExtensionConfig): Promise<AuthState> {
    const token = await this.getSessionToken();
    if (token) {
      try {
        await this.api.postJson<{ authenticated: boolean; logged_out: boolean }>({
          baseUrl: config.cloudBackendUrl,
          path: "/auth/logout",
          bearerToken: token,
          timeoutMs: 5000,
          confirmRemoteAuth: this.confirmRemoteAuth,
        });
      } catch (err) {
        logger.warn(`Cloud logout request failed (clearing local secret anyway): ${err instanceof Error ? err.message : String(err)}`);
      }
    }
    await this.clearStoredToken();
    return { status: "signed_out" };
  }

  public async clearStoredToken(): Promise<void> {
    await this.secrets.delete(SECRET_SESSION_TOKEN_KEY);
  }

  private async exchangeHandoffCode(
    config: ExtensionConfig,
    code: string,
    codeVerifier: string,
  ): Promise<AuthState> {
    const exchanged = await this.api.postJson<ExtensionExchangeResponse>({
      baseUrl: config.cloudBackendUrl,
      path: "/auth/extension/exchange",
      body: { code, code_verifier: codeVerifier },
      timeoutMs: 10_000,
    });

    await this.secrets.store(SECRET_SESSION_TOKEN_KEY, exchanged.session_token);
    logger.info(`Authenticated VS Code extension session for @${exchanged.user.login}`);

    return {
      status: "authenticated",
      user: exchanged.user,
      expiresAt: exchanged.expires_at,
    };
  }

  private cleanupPendingAuth(cancelReason?: string): void {
    this.pendingUriCallback = null;
    if (this.activeCallbackServer) {
      try {
        this.activeCallbackServer.close();
      } catch {
        // Ignore close errors during cleanup.
      }
      this.activeCallbackServer = null;
    }
    if (cancelReason && this.activeLoginReject) {
      const reject = this.activeLoginReject;
      this.activeLoginReject = null;
      reject(new DependencyDoctorError("request_cancelled", cancelReason));
    } else {
      this.activeLoginReject = null;
    }
  }
}
