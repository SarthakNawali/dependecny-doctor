import { requireUser } from "./auth";

export function profile(email: string) {
  const user = requireUser(email);
  return { name: user.email.split("@")[0], email: user.email };
}
