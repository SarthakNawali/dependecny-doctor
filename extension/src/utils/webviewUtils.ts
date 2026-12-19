import * as crypto from "crypto";
import * as vscode from "vscode";

export function getNonce(): string {
  return crypto.randomBytes(24).toString("base64url");
}

export function getWebviewHtml(
  webview: vscode.Webview,
  extensionUri: vscode.Uri,
  surface: "sidebar" | "graph",
): string {
  const distRoot = vscode.Uri.joinPath(extensionUri, "dist", "webview");
  const scriptUri = webview.asWebviewUri(vscode.Uri.joinPath(distRoot, "assets", "index.js"));
  const styleUri = webview.asWebviewUri(vscode.Uri.joinPath(distRoot, "assets", "index.css"));
  const nonce = getNonce();

  // React Flow assigns transform and dimension styles inline on nodes/edges, requiring style-src 'unsafe-inline'.
  const csp = [
    `default-src 'none'`,
    `img-src ${webview.cspSource} data: https://avatars.githubusercontent.com`,
    `style-src ${webview.cspSource} 'unsafe-inline'`,
    `script-src 'nonce-${nonce}'`,
    `font-src ${webview.cspSource}`,
    `connect-src 'none'`,
  ].join("; ");

  return `<!DOCTYPE html>
<html lang="en">
  <head>
    <meta charset="UTF-8" />
    <meta http-equiv="Content-Security-Policy" content="${csp}" />
    <meta name="viewport" content="width=device-width, initial-scale=1.0" />
    <title>Dependency Doctor</title>
    <link rel="stylesheet" href="${styleUri.toString()}" />
  </head>
  <body data-surface="${surface}">
    <div id="root"></div>
    <script nonce="${nonce}" type="module" src="${scriptUri.toString()}"></script>
  </body>
</html>`;
}
