import { createClient, type SupabaseClient } from "@supabase/supabase-js";

const url = import.meta.env.VITE_SUPABASE_URL as string | undefined;
const key = (import.meta.env.VITE_SUPABASE_PUBLISHABLE_KEY ?? import.meta.env.VITE_SUPABASE_ANON_KEY) as string | undefined;

// Read the auth link before the client consumes the URL fragment.
const linkParams = new URLSearchParams(window.location.hash.slice(1));
/** The page was opened from a password-reset email: ask for a new password before entering the app. */
export const openedFromRecovery = linkParams.get("type") === "recovery";
/** An email link that no longer works (expired or already used). */
export const authLinkError = linkParams.get("error_code") ?? (linkParams.get("error") ? "link_error" : null);
if (authLinkError) window.history.replaceState(null, "", window.location.pathname + window.location.search);

/** Where links in auth emails lead: this app's own address, including the subpath on GitHub Pages. */
export const appUrl = () => window.location.origin + import.meta.env.BASE_URL;

/** Supabase auth errors come in English; the common ones in Russian. */
export function authMessage(err: unknown): string {
  const m = (err as Error)?.message ?? String(err);
  if (/invalid login credentials/i.test(m)) return "Неверный email или пароль.";
  if (/rate limit|only request this after|security purposes/i.test(m)) return "Слишком много писем за короткое время. Подождите немного и попробуйте снова.";
  if (/should be different/i.test(m)) return "Новый пароль должен отличаться от старого.";
  if (/at least \d+ characters|password should be/i.test(m)) return "Пароль слишком короткий: нужно не меньше 6 символов.";
  if (/already registered/i.test(m)) return "Этот email уже зарегистрирован. Войдите или восстановите пароль.";
  if (/email not confirmed/i.test(m)) return "Email не подтверждён: перейдите по ссылке из письма.";
  if (/auth session missing|session.*expired/i.test(m)) return "Ссылка устарела. Запросите восстановление пароля ещё раз.";
  return m;
}

/** null when Supabase is not configured: the app then runs in local mode without sign-in. */
export const supabase: SupabaseClient | null = url && key ? createClient(url, key) : null;

export async function accessToken(): Promise<string | null> {
  if (!supabase) return null;
  const { data } = await supabase.auth.getSession();
  return data.session?.access_token ?? null;
}
