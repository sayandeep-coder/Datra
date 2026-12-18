import type { Metadata, Viewport } from "next";
import { Poppins, Source_Code_Pro } from "next/font/google";
import "./globals.css";
import { Providers } from "@/components/ui/Providers";

const poppins = Poppins({ subsets: ["latin"], weight: ["400", "500", "600"], variable: "--font-poppins", display: "swap" });
const mono = Source_Code_Pro({ subsets: ["latin"], variable: "--font-mono", display: "swap" });

export const metadata: Metadata = { title: "Datra — Talk to your data", description: "Conversational business intelligence." };
export const viewport: Viewport = { themeColor: "#0C0E11", colorScheme: "dark" };

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className={`${poppins.variable} ${mono.variable}`}>
      <body>
        <a href="#main" className="sr-only focus:not-sr-only focus:absolute focus:left-2 focus:top-2 focus:z-50 focus:rounded focus:bg-primary focus:px-3 focus:py-2 focus:text-on-primary">
          Skip to content
        </a>
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
