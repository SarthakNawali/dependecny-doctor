export function requireUser(email: string) {
  const normalized = email.trim().toLowerCase();
  if (!normalized.includes("@")) throw new Error("Email required");
  return { email: normalized };
}
