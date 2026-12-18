import { useCallback, useEffect, useRef, useState } from "react";
import { hospitalApi } from "../services/api";
import type { AgentStep, ToolCallTrace } from "../types/hospital";

export interface VoiceTranscriptEntry {
  id: string;
  speaker: "user" | "agent" | "system";
  text: string;
  timestamp: string;
}

export type VoiceEngineMode = "gemini-live" | "browser-fallback";
export type VoiceConnectionState = "idle" | "connecting" | "connected" | "error";

function downsampleTo16kPcm(input: Float32Array, sourceRate: number): ArrayBuffer {
  const targetRate = 16000;
  const ratio = sourceRate / targetRate;
  const outLength = Math.max(1, Math.floor(input.length / ratio));
  const buffer = new ArrayBuffer(outLength * 2);
  const view = new DataView(buffer);

  for (let i = 0; i < outLength; i++) {
    const idx = Math.min(input.length - 1, Math.floor(i * ratio));
    const sample = Math.max(-1, Math.min(1, input[idx]));
    view.setInt16(i * 2, sample < 0 ? sample * 0x8000 : sample * 0x7fff, true);
  }
  return buffer;
}

function arrayBufferToBase64(buf: ArrayBuffer): string {
  const bytes = new Uint8Array(buf);
  let binary = "";
  for (let i = 0; i < bytes.byteLength; i++) {
    binary += String.fromCharCode(bytes[i]);
  }
  return btoa(binary);
}

function base64ToPcm24kFloat32(b64: string): Float32Array {
  const binary = atob(b64);
  const len = binary.length;
  const bytes = new Uint8Array(len);
  for (let i = 0; i < len; i++) {
    bytes[i] = binary.charCodeAt(i);
  }
  const view = new DataView(bytes.buffer);
  const samples = new Float32Array(Math.floor(len / 2));
  for (let i = 0; i < samples.length; i++) {
    const int16 = view.getInt16(i * 2, true);
    samples[i] = int16 / 32768;
  }
  return samples;
}

function buildVoiceWsUrl(sessionId: string, voice: string): string {
  const apiBase = import.meta.env.VITE_API_BASE_URL as string | undefined;
  let token = "";
  try {
    const raw = localStorage.getItem("medflow_auth");
    if (raw) token = JSON.parse(raw).access_token ?? "";
  } catch {
    token = "";
  }

  const params = new URLSearchParams({ session_id: sessionId, voice });
  if (token) params.set("token", token);

  if (apiBase) {
    const wsBase = apiBase.replace(/^http/i, "ws").replace(/\/$/, "");
    return `${wsBase}/api/voice/ws?${params.toString()}`;
  }
  const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
  return `${proto}//${window.location.host}/api/voice/ws?${params.toString()}`;
}

export function useVoiceAgent(sessionId: string) {
  const [connectionState, setConnectionState] = useState<VoiceConnectionState>("idle");
  const [engineMode, setEngineMode] = useState<VoiceEngineMode>("gemini-live");
  const [selectedVoice, setSelectedVoice] = useState("Aoede");
  const [presetVoices, setPresetVoices] = useState<string[]>([
    "Aoede",
    "Kore",
    "Puck",
    "Charon",
    "Fenrir",
  ]);
  const [muted, setMuted] = useState(false);
  const [isSpeaking, setIsSpeaking] = useState(false);
  const [micLevel, setMicLevel] = useState(0);
  const [transcripts, setTranscripts] = useState<VoiceTranscriptEntry[]>([]);
  const [agentSteps, setAgentSteps] = useState<AgentStep[]>([]);
  const [toolCalls, setToolCalls] = useState<ToolCallTrace[]>([]);
  const [pendingConfirmation, setPendingConfirmation] = useState<{
    message: string;
    details: Record<string, unknown> | null;
  } | null>(null);
  const [bookedNotice, setBookedNotice] = useState<{
    appointment_id?: string | null;
    message: string;
  } | null>(null);
  const [error, setError] = useState<string | null>(null);

  const wsRef = useRef<WebSocket | null>(null);
  const captureCtxRef = useRef<AudioContext | null>(null);
  const playbackCtxRef = useRef<AudioContext | null>(null);
  const mediaStreamRef = useRef<MediaStream | null>(null);
  const processorRef = useRef<ScriptProcessorNode | null>(null);
  const scheduledSourcesRef = useRef<AudioBufferSourceNode[]>([]);
  const nextPlayTimeRef = useRef<number>(0);
  const mutedRef = useRef(false);
  const recognitionRef = useRef<any>(null);

  useEffect(() => {
    mutedRef.current = muted;
  }, [muted]);

  useEffect(() => {
    hospitalApi
      .getVoiceStatus()
      .then((s) => {
        if (s.preset_voices?.length) setPresetVoices(s.preset_voices);
        if (!s.gemini_live_configured) setEngineMode("browser-fallback");
      })
      .catch(() => {});
  }, []);

  const appendTranscript = useCallback(
    (speaker: VoiceTranscriptEntry["speaker"], text: string, mergeIfSame = false) => {
      const cleaned = text;
      if (!cleaned.trim()) return;
      setTranscripts((prev) => {
        const last = prev[prev.length - 1];
        if (mergeIfSame && last && last.speaker === speaker) {
          return [
            ...prev.slice(0, -1),
            { ...last, text: `${last.text}${last.text.endsWith(" ") || cleaned.startsWith(" ") ? "" : " "}${cleaned}` },
          ];
        }
        return [
          ...prev,
          {
            id: `${Date.now()}_${Math.random().toString(36).slice(2, 7)}`,
            speaker,
            text: cleaned.trim(),
            timestamp: new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" }),
          },
        ];
      });
    },
    []
  );

  const clearAudioQueue = useCallback(() => {
    for (const src of scheduledSourcesRef.current) {
      try {
        src.stop();
      } catch {
        // Ignore already stopped
      }
    }
    scheduledSourcesRef.current = [];
    if (playbackCtxRef.current) {
      nextPlayTimeRef.current = playbackCtxRef.current.currentTime;
    }
    setIsSpeaking(false);
  }, []);

  const schedulePcm24kPlayback = useCallback((b64: string) => {
    const ctx = playbackCtxRef.current;
    if (!ctx) return;
    if (ctx.state === "suspended") void ctx.resume();

    const samples = base64ToPcm24kFloat32(b64);
    const audioBuffer = ctx.createBuffer(1, samples.length, 24000);
    audioBuffer.getChannelData(0).set(samples);

    const src = ctx.createBufferSource();
    src.buffer = audioBuffer;
    src.connect(ctx.destination);

    const startAt = Math.max(ctx.currentTime + 0.02, nextPlayTimeRef.current);
    nextPlayTimeRef.current = startAt + audioBuffer.duration;
    setIsSpeaking(true);

    src.onended = () => {
      scheduledSourcesRef.current = scheduledSourcesRef.current.filter((s) => s !== src);
      if (scheduledSourcesRef.current.length === 0) {
        setIsSpeaking(false);
      }
    };
    scheduledSourcesRef.current.push(src);
    src.start(startAt);
  }, []);

  const disconnect = useCallback(() => {
    clearAudioQueue();
    if (recognitionRef.current) {
      try {
        recognitionRef.current.stop();
      } catch {}
      recognitionRef.current = null;
    }
    if (processorRef.current) {
      processorRef.current.disconnect();
      processorRef.current = null;
    }
    if (mediaStreamRef.current) {
      mediaStreamRef.current.getTracks().forEach((t) => t.stop());
      mediaStreamRef.current = null;
    }
    if (captureCtxRef.current) {
      void captureCtxRef.current.close();
      captureCtxRef.current = null;
    }
    if (playbackCtxRef.current) {
      void playbackCtxRef.current.close();
      playbackCtxRef.current = null;
    }
    if (wsRef.current) {
      if (wsRef.current.readyState === WebSocket.OPEN) {
        wsRef.current.send(JSON.stringify({ type: "close" }));
      }
      wsRef.current.close();
      wsRef.current = null;
    }
    window.speechSynthesis?.cancel();
    setMicLevel(0);
    setConnectionState("idle");
  }, [clearAudioQueue]);

  useEffect(() => () => disconnect(), [disconnect]);

  const startBrowserFallback = useCallback(async () => {
    const SpeechRec =
      (window as any).SpeechRecognition || (window as any).webkitSpeechRecognition;
    if (!SpeechRec) {
      setError("This browser does not support Web Speech API. Use Chrome/Edge or Gemini Live mode.");
      setConnectionState("error");
      return;
    }

    setEngineMode("browser-fallback");
    setConnectionState("connected");
    appendTranscript("system", "Connected using Browser Speech Fallback + LangGraph.");

    const rec = new SpeechRec();
    rec.continuous = true;
    rec.interimResults = false;
    rec.lang = "en-US";
    recognitionRef.current = rec;

    rec.onresult = async (event: any) => {
      const last = event.results[event.results.length - 1];
      if (!last?.isFinal) return;
      const text = last[0]?.transcript?.trim();
      if (!text) return;

      appendTranscript("user", text);
      try {
        let finalReply = "";
        await hospitalApi.streamChat(text, sessionId, {
          onAgentStep: (s) => setAgentSteps((prev) => [...prev.slice(-8), s]),
          onToolCall: (tc) => setToolCalls((prev) => [...prev.slice(-8), tc]),
          onDone: (res) => {
            finalReply = res.response;
            if (res.requires_confirmation) {
              setPendingConfirmation({
                message: res.response,
                details: res.pending_confirmation,
              });
            } else {
              setPendingConfirmation(null);
            }
          },
        });
        if (finalReply) {
          appendTranscript("agent", finalReply);
          if ("speechSynthesis" in window) {
            window.speechSynthesis.cancel();
            const utter = new SpeechSynthesisUtterance(finalReply);
            utter.onstart = () => setIsSpeaking(true);
            utter.onend = () => setIsSpeaking(false);
            window.speechSynthesis.speak(utter);
          }
        }
      } catch (err) {
        setError(err instanceof Error ? err.message : "Voice turn failed");
      }
    };

    rec.onerror = (ev: any) => {
      if (ev.error !== "no-speech" && ev.error !== "aborted") {
        setError(`Speech recognition error: ${ev.error}`);
      }
    };

    rec.start();
  }, [appendTranscript, sessionId]);

  const connect = useCallback(
    async (modeOverride?: VoiceEngineMode) => {
      disconnect();
      setError(null);
      setAgentSteps([]);
      setToolCalls([]);
      setPendingConfirmation(null);
      setConnectionState("connecting");

      const targetMode = modeOverride ?? engineMode;
      if (targetMode === "browser-fallback") {
        await startBrowserFallback();
        return;
      }

      try {
        const stream = await navigator.mediaDevices.getUserMedia({
          audio: {
            echoCancellation: true,
            noiseSuppression: true,
            autoGainControl: true,
          },
        });
        mediaStreamRef.current = stream;

        const captureCtx = new AudioContext();
        captureCtxRef.current = captureCtx;
        const playbackCtx = new AudioContext({ sampleRate: 24000 });
        playbackCtxRef.current = playbackCtx;
        nextPlayTimeRef.current = playbackCtx.currentTime;

        const ws = new WebSocket(buildVoiceWsUrl(sessionId, selectedVoice));
        wsRef.current = ws;

        ws.onopen = () => {
          const source = captureCtx.createMediaStreamSource(stream);
          const processor = captureCtx.createScriptProcessor(4096, 1, 1);
          processorRef.current = processor;

          processor.onaudioprocess = (e) => {
            const inputData = e.inputBuffer.getChannelData(0);
            let sum = 0;
            for (let i = 0; i < inputData.length; i++) sum += inputData[i] * inputData[i];
            const rms = Math.sqrt(sum / inputData.length);
            setMicLevel(mutedRef.current ? 0 : Math.min(1, rms * 6));

            if (mutedRef.current || ws.readyState !== WebSocket.OPEN) return;
            const pcm16k = downsampleTo16kPcm(inputData, captureCtx.sampleRate);
            ws.send(JSON.stringify({ type: "audio", data: arrayBufferToBase64(pcm16k) }));
          };

          source.connect(processor);
          processor.connect(captureCtx.destination);
        };

        ws.onmessage = (event) => {
          const msg = JSON.parse(event.data);
          if (msg.type === "ready") {
            setEngineMode("gemini-live");
            setConnectionState("connected");
            appendTranscript("system", `Connected to Gemini 4 Live (${msg.voice}). Speak naturally.`);
          } else if (msg.type === "audio" && msg.data) {
            schedulePcm24kPlayback(msg.data);
          } else if (msg.type === "input_transcript" && msg.text) {
            appendTranscript("user", msg.text, true);
          } else if (msg.type === "output_transcript" && msg.text) {
            appendTranscript("agent", msg.text, true);
          } else if (msg.type === "interrupted") {
            clearAudioQueue();
          } else if (msg.type === "agent_step") {
            setAgentSteps((prev) => [
              ...prev.slice(-8),
              { agent: msg.agent, action: msg.action, status: msg.status },
            ]);
          } else if (msg.type === "tool_call") {
            setToolCalls((prev) => [...prev.slice(-8), msg]);
          } else if (msg.type === "confirmation_required") {
            setPendingConfirmation({
              message: msg.message,
              details: msg.pending_confirmation,
            });
          } else if (msg.type === "mutation_executed") {
            setPendingConfirmation(null);
            setBookedNotice({
              appointment_id: msg.appointment_id,
              message: msg.message ?? "Appointment updated in database.",
            });
          } else if (msg.type === "turn_complete") {
            // Keep confirmation card visible until acted on or next turn
          } else if (msg.type === "error") {
            setError(msg.message);
            setConnectionState("error");
          }
        };

        ws.onerror = () => {
          setError("Voice WebSocket connection error. Ensure FastAPI backend is running on port 8000.");
          setConnectionState("error");
        };

        ws.onclose = () => {
          setConnectionState((prev) => (prev === "error" ? "error" : "idle"));
        };
      } catch (err) {
        setError(
          err instanceof Error
            ? err.message
            : "Microphone permission denied or audio device unavailable."
        );
        setConnectionState("error");
      }
    },
    [
      appendTranscript,
      clearAudioQueue,
      disconnect,
      engineMode,
      schedulePcm24kPlayback,
      selectedVoice,
      sessionId,
      startBrowserFallback,
    ]
  );

  const sendTextTurn = useCallback(
    async (text: string) => {
      const cleaned = text.trim();
      if (!cleaned) return;
      appendTranscript("user", cleaned);

      if (cleaned.toLowerCase() === "yes" || cleaned.toLowerCase() === "no") {
        setPendingConfirmation(null);
      }

      if (wsRef.current && wsRef.current.readyState === WebSocket.OPEN) {
        wsRef.current.send(JSON.stringify({ type: "text", text: cleaned }));
      } else if (engineMode === "browser-fallback" && connectionState === "connected") {
        await hospitalApi.streamChat(cleaned, sessionId, {
          onAgentStep: (s) => setAgentSteps((prev) => [...prev.slice(-8), s]),
          onToolCall: (tc) => setToolCalls((prev) => [...prev.slice(-8), tc]),
          onDone: (res) => {
            appendTranscript("agent", res.response);
            if ("speechSynthesis" in window) {
              const u = new SpeechSynthesisUtterance(res.response);
              window.speechSynthesis.speak(u);
            }
          },
        });
      }
    },
    [appendTranscript, connectionState, engineMode, sessionId]
  );

  const flushSpeechTurn = useCallback(() => {
    if (wsRef.current && wsRef.current.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify({ type: "audio_end" }));
    }
  }, []);

  return {
    connectionState,
    engineMode,
    setEngineMode,
    selectedVoice,
    setSelectedVoice,
    presetVoices,
    muted,
    setMuted,
    isSpeaking,
    micLevel,
    transcripts,
    agentSteps,
    toolCalls,
    pendingConfirmation,
    bookedNotice,
    error,
    connect,
    disconnect,
    sendTextTurn,
    flushSpeechTurn,
  };
}
