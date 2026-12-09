import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "AIEraser — remove the Gemini watermark",
  description: "Upload a clip and erase the visible Gemini/Veo watermark.",
};

export default function RootLayout({
  children,
}: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
