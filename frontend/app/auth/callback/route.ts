import { NextResponse } from "next/server";
import { createClient } from "@/lib/supabase/server";
import { isAllowedEmail } from "@/lib/supabase/admin";

export async function GET(request: Request) {
  const { searchParams, origin } = new URL(request.url);
  const code = searchParams.get("code");

  if (code) {
    const supabase = await createClient();
    const { data, error } = await supabase.auth.exchangeCodeForSession(code);
    if (!error) {
      const email = data.user?.email;
      if (await isAllowedEmail(email)) {
        return NextResponse.redirect(`${origin}/`);
      }
      // Authenticated with Google, but not on the team list -- revoke the
      // session immediately rather than leaving them signed in.
      await supabase.auth.signOut();
      return NextResponse.redirect(`${origin}/login?denied=${encodeURIComponent(email ?? "")}`);
    }
  }

  return NextResponse.redirect(`${origin}/login`);
}
