import Uploader from "@/components/Uploader";

export default function Home() {
  return (
    <main className="shell">
      <header className="hero">
        <span className="badge">local · ffmpeg</span>
        <h1>
          Erase the <span className="accent">Gemini</span> watermark
        </h1>
        <p className="lede">
          Upload a short clip, pick the corner where the sparkle sits, and
          download a clean copy.
        </p>
      </header>

      <Uploader />

      <footer className="foot">
        <p>
          Removes the visible sparkle only. Veo videos also embed an invisible
          SynthID watermark, and stripping watermarks may violate Google&apos;s
          terms — use only on content you own.
        </p>
      </footer>
    </main>
  );
}
