import type { Metadata } from 'next';
import './globals.css';
export const metadata: Metadata = { title: 'PEYTN PICKS | Market Intelligence', description: 'Independent market research and paper prediction tracking.' };
export default function RootLayout({children}:{children:React.ReactNode}) { return <html lang="en"><body>{children}</body></html>; }
