import { Copy, Mic, Square } from "lucide-react";
import { useRef, useState } from "react";
import { Button, Notice } from "../../components/ui";
import { ConsentPanel, FileOutCard, FilePick, OpStatus, PageTitle, Unavailable, useAi, useOperation, type FileOut } from "../../components/ai/shared";
import { formWith, post } from "../../lib/aiApi";
import { DOC_EXTS } from "./exts";

type Recognition = { start: () => void; stop: () => void; lang: string; interimResults: boolean; continuous: boolean; onresult: ((e: { results: ArrayLike<ArrayLike<{ transcript: string }>> }) => void) | null; onerror: ((e: { error: string }) => void) | null; onend: (() => void) | null };
const getRecognition = (): (new () => Recognition) | null => {
  const w = window as unknown as { SpeechRecognition?: new () => Recognition; webkitSpeechRecognition?: new () => Recognition };
  return w.SpeechRecognition ?? w.webkitSpeechRecognition ?? null;
};

export function AiAudio() {
  const { status, options } = useAi();
  const [file, setFile] = useState<File | null>(null);
  const op = useOperation<FileOut>();
  const audio = status?.audio;
  const [text, setText] = useState("");
  const [listening, setListening] = useState(false);
  const [voiceError, setVoiceError] = useState("");
  const rec = useRef<Recognition | null>(null);
  const Ctor = getRecognition();

  const toggleVoice = () => {
    if (listening) { rec.current?.stop(); return; }
    if (!Ctor) return;
    const r = new Ctor();
    r.lang = navigator.language || "en-IN"; r.interimResults = false; r.continuous = false;
    r.onresult = (e) => setText((t) => (t ? t + " " : "") + Array.from(e.results).map((x) => x[0].transcript).join(" "));
    r.onerror = (e) => setVoiceError(e.error === "not-allowed" ? "Microphone permission was denied. You can type your request instead." : `Voice input stopped (${e.error}). You can type instead.`);
    r.onend = () => setListening(false);
    rec.current = r; setVoiceError(""); setListening(true); r.start();
  };

  return (
    <div className="space-y-10">
      <section className="space-y-4" aria-labelledby="speak-h">
        <PageTitle title="File to Audio">Listen to a document. Local Piper keeps everything on the server; cloud speech sends the text to your provider and needs your consent.</PageTitle>
        {status && audio && !audio.available && <Unavailable reason={audio.reason} />}
        {audio?.available && !audio.local_piper && <ConsentPanel sensitiveHint />}
        <FilePick accept={DOC_EXTS} file={file} onFile={(f) => { setFile(f); op.reset(); }} disabled={op.state.kind === "running"} />
        <Button disabled={!file || !audio?.available} loading={op.state.kind === "running"} onClick={() => file && op.run("Generating audio…", () => post<FileOut>("/api/ai/audio/speak", formWith(file, {}, options), { timeoutMs: 600_000 }))}>Create audio</Button>
        <OpStatus state={op.state} />
        {op.state.kind === "done" && <FileOutCard out={op.state.value} tool="Audio" onReset={() => op.reset()} />}
      </section>
      <section className="space-y-4" aria-labelledby="voice-h">
        <h2 id="voice-h" className="text-2xl font-bold">Voice input</h2>
        <p className="text-ink-soft">Dictate a request, then copy it into Prompt Conversion. Every voice feature has a typed alternative: just type in the box.</p>
        <Notice kind="warn" title="Where does your voice go?">Voice input uses your <strong>browser's</strong> speech recognition. In Chrome and Edge the audio is sent to the browser vendor's speech service, not to ConvertX. If you'd rather not, type your request.</Notice>
        <label className="block"><span className="sr-only">Your request</span><textarea className="block min-h-24 w-full rounded-(--radius-field) border border-line-strong p-3" value={text} onChange={(e) => setText(e.target.value)} placeholder="Type here, or press the microphone and speak" /></label>
        <div className="flex flex-wrap items-center gap-3">
          <Button variant="secondary" onClick={toggleVoice} disabled={!Ctor} aria-pressed={listening}>{listening ? <><Square className="size-4" aria-hidden /> Stop</> : <><Mic className="size-4" aria-hidden /> Speak</>}</Button>
          <Button variant="ghost" onClick={() => void navigator.clipboard?.writeText(text)} disabled={!text}><Copy className="size-4" aria-hidden /> Copy text</Button>
          {!Ctor && <span className="text-sm text-ink-soft">This browser doesn't support speech recognition. Typing works everywhere.</span>}
        </div>
        {voiceError && <Notice kind="warn">{voiceError}</Notice>}
      </section>
    </div>
  );
}
