import { redirect } from "next/navigation";
import { LoginForm } from "./LoginForm";
import { getServerSession } from "@/lib/server-session";

export const dynamic = "force-dynamic";

export default async function LoginPage() {
  const session = await getServerSession();
  if (session.state === "authenticated") redirect("/"); // already signed in
  return <LoginForm backendDown={session.state === "down"} />;
}
