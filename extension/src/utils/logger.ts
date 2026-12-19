import * as vscode from "vscode";

export function redactSensitiveText(input: string): string {
  return input
    .replace(/Bearer\s+[A-Za-z0-9\-._~+/]+=*/gi, "Bearer [REDACTED]")
    .replace(/(token|secret|password|code_verifier|session_token)=([^\s&]+)/gi, "$1=[REDACTED]")
    .replace(/gh[pousr]_[A-Za-z0-9_]+/g, "[REDACTED_GITHUB_TOKEN]");
}

class ExtensionLogger {
  private channel: vscode.OutputChannel | undefined;

  public init(context?: vscode.ExtensionContext): void {
    if (!this.channel) {
      this.channel = vscode.window.createOutputChannel("Dependency Doctor");
      if (context) {
        context.subscriptions.push(this.channel);
      }
    }
  }

  public info(message: string): void {
    this.write("INFO", message);
  }

  public warn(message: string): void {
    this.write("WARN", message);
  }

  public error(message: string, err?: unknown): void {
    const suffix =
      err instanceof Error ? ` (${err.name}: ${err.message})` : err ? ` (${String(err)})` : "";
    this.write("ERROR", `${message}${suffix}`);
  }

  public show(): void {
    this.channel?.show(true);
  }

  private write(level: string, message: string): void {
    const line = `[${new Date().toISOString()}] [${level}] ${redactSensitiveText(message)}`;
    this.channel?.appendLine(line);
  }
}

export const logger = new ExtensionLogger();
