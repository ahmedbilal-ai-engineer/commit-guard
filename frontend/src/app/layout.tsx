import type { Metadata } from "next";
import type { CSSProperties } from "react";
import { getActiveTenantBrand } from "@/config/tenant";
import "@/styles/globals.css";

const brand = getActiveTenantBrand();

export const metadata: Metadata = {
  title: `${brand.name} — Pre-Push Agentic Code Reviewer`,
  description: brand.subheadline,
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  const tokenStyle: Record<string, string> = {
    ...brand.tokens,
    "--font-display": brand.fonts.display,
    "--font-body": brand.fonts.body,
    "--font-mono": brand.fonts.mono,
  };

  return (
    <html lang="en" style={tokenStyle as CSSProperties}>
      <head>
        <link rel="preconnect" href="https://fonts.googleapis.com" />
        <link rel="preconnect" href="https://fonts.gstatic.com" crossOrigin="anonymous" />
        <link href={brand.fonts.google_fonts_url} rel="stylesheet" />
      </head>
      <body className="bg-canvas text-textPrimary font-body antialiased min-h-screen">
        {children}
      </body>
    </html>
  );
}
