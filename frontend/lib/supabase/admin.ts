import { createClient as createSupabaseClient } from "@supabase/supabase-js";

// Server-only: reads SUPABASE_SECRET_KEY (no NEXT_PUBLIC_ prefix, so Next.js
// never ships it to the browser bundle). Used exclusively by
// route.ts/middleware.ts to check `allowed_users`, which is RLS-locked --
// the anon key the rest of the frontend uses can't read it at all.
export function createAdminClient() {
  return createSupabaseClient(
    process.env.NEXT_PUBLIC_SUPABASE_URL!,
    process.env.SUPABASE_SECRET_KEY!
  );
}

export async function isAllowedEmail(email: string | null | undefined): Promise<boolean> {
  if (!email) return false;
  const admin = createAdminClient();
  const { data } = await admin.from("allowed_users").select("email").eq("email", email).single();
  return !!data;
}
