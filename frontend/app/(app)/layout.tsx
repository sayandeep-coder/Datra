import { redirect } from "next/navigation";
import { AppShell } from "@/components/ui/AppShell";
import { getServerSession } from "@/lib/server-session";

export const dynamic = "force-dynamic";

export default async function AppLayout({ children }: { children: React.ReactNode }) {
  const session = await getServerSession();
  if (session.state === "anonymous") redirect("/login"); // decided on the server: no flash of the workspace
  return <AppShell session={session.state === "authenticated" ? { csrf: session.csrf, expiresIn: session.expiresIn } : null}>{children}</AppShell>;
}
