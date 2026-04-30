import "./globals.css";

export const metadata = {
  title: "Kalsher Market Intelligence",
  description: "Kalshi event-contract intelligence dashboard",
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="en" className="dark">
      <body>{children}</body>
    </html>
  );
}
