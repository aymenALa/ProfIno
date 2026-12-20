import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "ProfIno",
  description: "ProfIno AI learning and research foundation",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
