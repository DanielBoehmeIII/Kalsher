import { NextResponse } from "next/server";

const BACKEND_URL = process.env.KALSHER_API_URL ?? "http://127.0.0.1:8000";

export async function GET() {
  try {
    const response = await fetch(`${BACKEND_URL}/scan`, { cache: "no-store" });
    const text = await response.text();
    if (!response.ok) {
      return NextResponse.json(
        {
          error: `Backend scan failed: ${response.status} ${response.statusText}`,
          detail: text,
          backend_url: BACKEND_URL,
          fetched_at: new Date().toISOString(),
        },
        { status: response.status },
      );
    }
    const payload = JSON.parse(text);
    return NextResponse.json({
      ...payload,
      backend_url: BACKEND_URL,
      fetched_at: new Date().toISOString(),
    });
  } catch (error) {
    return NextResponse.json(
      {
        error: error instanceof Error ? error.message : "Backend unreachable",
        backend_url: BACKEND_URL,
        fetched_at: new Date().toISOString(),
      },
      { status: 503 },
    );
  }
}
