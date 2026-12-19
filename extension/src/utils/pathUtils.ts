import * as path from "path";
import { IGNORED_PATH_SEGMENTS, SUPPORTED_SOURCE_EXTENSIONS } from "./constants";

export function toPosixPath(filePath: string): string {
  return filePath.replace(/\\/g, "/");
}

export function isSupportedSourceFile(filePath: string): boolean {
  const normalized = toPosixPath(filePath).toLowerCase();
  const segments = normalized.split("/").filter(Boolean);
  if (segments.some((segment) => IGNORED_PATH_SEGMENTS.has(segment))) {
    return false;
  }
  return SUPPORTED_SOURCE_EXTENSIONS.some((ext) => normalized.endsWith(ext));
}

export function isValidRelativeRepoPath(relativePath: string): boolean {
  if (!relativePath || relativePath.includes("\0")) {
    return false;
  }
  if (/^[A-Za-z]:/.test(relativePath) || relativePath.startsWith("/") || relativePath.startsWith("\\")) {
    return false;
  }
  const normalized = toPosixPath(relativePath);
  const parts = normalized.split("/");
  return !parts.some((part) => part === "" || part === "." || part === "..");
}

export function resolveSafeWorkspacePath(rootPath: string, relativePath: string): string | null {
  if (!rootPath || !isValidRelativeRepoPath(relativePath)) {
    return null;
  }
  const resolvedRoot = path.resolve(rootPath);
  const resolvedTarget = path.resolve(resolvedRoot, ...toPosixPath(relativePath).split("/"));
  const rootCmp = process.platform === "win32" ? resolvedRoot.toLowerCase() : resolvedRoot;
  const targetCmp = process.platform === "win32" ? resolvedTarget.toLowerCase() : resolvedTarget;
  const rootPrefix = rootCmp.endsWith(path.sep) ? rootCmp : `${rootCmp}${path.sep}`;

  if (targetCmp !== rootCmp && !targetCmp.startsWith(rootPrefix)) {
    return null;
  }
  return resolvedTarget;
}

export function buildGitHubBlobUrl(
  repoHtmlUrl: string,
  ref: string,
  relativePath: string,
  line?: number,
): string | null {
  if (!repoHtmlUrl || !ref || !isValidRelativeRepoPath(relativePath)) {
    return null;
  }
  let parsed: URL;
  try {
    parsed = new URL(repoHtmlUrl);
  } catch {
    return null;
  }
  if (parsed.protocol !== "https:" || (parsed.hostname !== "github.com" && !parsed.hostname.endsWith(".github.com"))) {
    return null;
  }
  const basePath = parsed.pathname.replace(/\/+$/, "");
  const encodedRef = encodeURIComponent(ref);
  const encodedFile = toPosixPath(relativePath)
    .split("/")
    .map((seg) => encodeURIComponent(seg))
    .join("/");
  const lineHash = typeof line === "number" && line > 0 ? `#L${line}` : "";
  return `${parsed.origin}${basePath}/blob/${encodedRef}/${encodedFile}${lineHash}`;
}
