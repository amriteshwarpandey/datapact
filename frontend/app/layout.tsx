import type { Metadata } from "next";
import { Bricolage_Grotesque } from "next/font/google";
import { SessionProvider } from "@/components/session";
import "./globals.css";

const bricolage = Bricolage_Grotesque({ subsets: ["latin"], variable: "--font-bricolage" });

export const metadata: Metadata = {
  title: { default: "DataPact", template: "%s | DataPact" },
  description: "Decide who may use your data, for what, and for how long. Take it back whenever you like.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className={bricolage.variable}>
      <body>
        <SessionProvider>{children}</SessionProvider>
      </body>
    </html>
  );
}
