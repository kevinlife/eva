import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  Activity,
  AlertCircle,
  Cpu,
  Film,
  Loader2,
  Play,
  RefreshCw,
  X,
  Zap,
} from 'lucide-react';
import {
  closePlaySession,
  createPlaySession,
  heartbeatPlaySession,
} from '../api/client';
import { formatBytes, formatNumber } from '../data/mockData';
import type {
  MediaStreamInfo,
  PlayMediaTarget,
  PlaySessionResponse,
  PlayerEngine,
  StreamQuality,
} from '../types/eva';

const QUALITY_OPTIONS: readonly {
  readonly id: StreamQuality;
  readonly label: string;
  readonly minHeight: number | null;
}[] = [
  { id: 'original', label: '原畫', minHeight: null },
  { id: '720p', label: '720p', minHeight: 720 },
  { id: '480p', label: '480p', minHeight: 480 },
];

function formatClockSec(sec: number): string {
  const total = Math.max(0, Math.floor(sec));
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  const s = total % 60;
  if (h > 0) return `${h}:${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`;
  return `${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`;
}

export interface VideoPlayerModalProps {
  readonly target: PlayMediaTarget | null;
  readonly engine: PlayerEngine;
  readonly onChangeEngine: (engine: PlayerEngine) => void;
  readonly onClose: () => void;
  readonly onStreamProbed?: (videoId: number) => void;
}

function formatDurationShort(sec: number | null | undefined): string | null {
  const total = Number(sec || 0);
  if (!Number.isFinite(total) || total <= 0) return null;
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  const s = Math.floor(total % 60);
  if (h > 0) return `${h}h${String(m).padStart(2, '0')}m`;
  if (m > 0) return `${m}m${String(s).padStart(2, '0')}s`;
  return `${s}s`;
}

function buildCodecSummary(info: MediaStreamInfo | null | undefined): string | null {
  if (!info || info.probe_status !== 'ok') return null;
  const parts: string[] = [];
  if (info.width && info.height) {
    if (info.height >= 2100 || info.width >= 3800) parts.push('4K');
    else parts.push(`${info.height}p`);
  }
  if (info.video_codec) parts.push(info.video_codec.toUpperCase());
  if (info.audio_codec) parts.push(info.audio_codec.toUpperCase());
  const dur = formatDurationShort(info.duration_sec);
  if (dur) parts.push(dur);
  return parts.length > 0 ? parts.join(' · ') : null;
}

interface ChromiumVideoElement extends HTMLVideoElement {
  webkitVideoDecodedByteCount?: number;
  webkitAudioDecodedByteCount?: number;
}

interface LivePlaybackStats {
  bitrateKbps: number | null;
  bitrateSource: 'decoded' | 'hls' | null;
  hlsBandwidthBps: number | null;
  liveFps: number | null;
  totalFrames: number | null;
  droppedFrames: number | null;
  bufferAheadSec: number;
  renderWidth: number | null;
  renderHeight: number | null;
  paused: boolean;
}

function formatBitrate(kbps: number | null | undefined): string {
  const n = Number(kbps);
  if (!Number.isFinite(n) || n <= 0) return '-';
  if (n >= 1000) {
    const mbps = n / 1000;
    return `${mbps >= 10 ? mbps.toFixed(1) : mbps.toFixed(2)} Mbps`;
  }
  return `${Math.round(n)} kbps`;
}

function formatFps(fps: number | null | undefined): string {
  const n = Number(fps);
  if (!Number.isFinite(n) || n <= 0) return '-';
  const rounded = Math.round(n * 100) / 100;
  return Number.isInteger(rounded) ? `${rounded} fps` : `${rounded.toFixed(2)} fps`;
}

function formatChannels(ch: number | null | undefined): string {
  const n = Number(ch);
  if (!Number.isFinite(n) || n <= 0) return '-';
  if (n === 1) return '單聲道';
  if (n === 2) return '2.0 立體聲';
  if (n === 6) return '5.1 環繞';
  if (n === 8) return '7.1 環繞';
  return `${n} ch`;
}

function formatSampleRate(hz: number | null | undefined): string {
  const n = Number(hz);
  if (!Number.isFinite(n) || n <= 0) return '-';
  const khz = n / 1000;
  return Number.isInteger(khz) ? `${khz} kHz` : `${khz.toFixed(1)} kHz`;
}

function formatBandwidthMBs(bps: number | null | undefined): string {
  const n = Number(bps);
  if (!Number.isFinite(n) || n <= 0) return '-';
  return `${(n / (1024 * 1024)).toFixed(2)} MB/s`;
}

function getBufferAheadSec(videoEl: HTMLVideoElement): number {
  const { buffered, currentTime } = videoEl;
  if (!buffered || buffered.length === 0) return 0;
  for (let i = 0; i < buffered.length; i += 1) {
    const start = buffered.start(i);
    const end = buffered.end(i);
    if (currentTime >= start - 0.25 && currentTime <= end) {
      return Math.max(0, end - currentTime);
    }
  }
  return 0;
}

export const VideoPlayerModal: React.FC<VideoPlayerModalProps> = ({
  target,
  engine,
  onChangeEngine,
  onClose,
  onStreamProbed,
}) => {
  const [session, setSession] = useState<PlaySessionResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [playbackError, setPlaybackError] = useState<string | null>(null);
  const [activeEngine, setActiveEngine] = useState<PlayerEngine>(engine);
  const [quality, setQuality] = useState<StreamQuality>('original');
  const [showStats, setShowStats] = useState(false);
  const [liveStats, setLiveStats] = useState<LivePlaybackStats | null>(null);

  const sessionIdRef = useRef<string | null>(null);
  const xgContainerRef = useRef<HTMLDivElement | null>(null);
  const nativeVideoRef = useRef<HTMLVideoElement | null>(null);
  const onStreamProbedRef = useRef(onStreamProbed);
  const hlsStatsRef = useRef<{ bitrateKbps: number | null; bandwidthBps: number | null }>({
    bitrateKbps: null,
    bandwidthBps: null,
  });
  const sampleRef = useRef<{
    ts: number;
    bytes: number | null;
    frames: number | null;
    videoEl: HTMLVideoElement | null;
  }>({ ts: 0, bytes: null, frames: null, videoEl: null });

  useEffect(() => {
    onStreamProbedRef.current = onStreamProbed;
  }, [onStreamProbed]);

  useEffect(() => {
    setActiveEngine(engine);
  }, [engine]);

  const releaseActiveSession = useCallback(() => {
    const sid = sessionIdRef.current;
    if (sid) {
      sessionIdRef.current = null;
      void closePlaySession(sid);
    }
  }, []);

  const loadSession = useCallback(
    async (
      fileId: number,
      options?: {
        readonly forceReprobe?: boolean;
        readonly quality?: StreamQuality;
        readonly startSec?: number;
      }
    ) => {
      releaseActiveSession();
      setSession(null);
      setPlaybackError(null);
      setLoading(true);
      try {
        const res = await createPlaySession(fileId, {
          forceReprobe: Boolean(options?.forceReprobe),
          quality: options?.quality ?? 'original',
          startSec: options?.startSec ?? 0,
        });
        if (res.session_id) {
          sessionIdRef.current = res.session_id;
        }
        setSession(res);
        onStreamProbedRef.current?.(res.video_id);
      } catch (err: unknown) {
        setPlaybackError(err instanceof Error ? err.message : '建立串流工作階段失敗');
      } finally {
        setLoading(false);
      }
    },
    [releaseActiveSession]
  );

  // 開啟／切換影片時建立播放工作階段（每次開新片預設原畫），關閉時回收後端 FFmpeg 進程與暫存檔
  useEffect(() => {
    setQuality('original');
    setShowStats(false);
    setLiveStats(null);
    hlsStatsRef.current = { bitrateKbps: null, bandwidthBps: null };
    sampleRef.current = { ts: 0, bytes: null, frames: null, videoEl: null };
    if (!target) {
      releaseActiveSession();
      setSession(null);
      setPlaybackError(null);
      setLoading(false);
      return;
    }
    void loadSession(target.file_id, {
      forceReprobe: false,
      quality: 'original',
      startSec: 0,
    });
    return () => {
      releaseActiveSession();
    };
  }, [target, loadSession, releaseActiveSession]);

  // HLS 會話心跳（每 15 秒一次，避免後端閒置回收）
  useEffect(() => {
    const sid = session?.session_id;
    if (!sid || !target) return;
    const timer = window.setInterval(() => {
      void heartbeatPlaySession(sid).catch(() => {});
    }, 15000);
    return () => window.clearInterval(timer);
  }, [session?.session_id, target]);

  // ESC 鍵關閉播放器
  useEffect(() => {
    if (!target) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.stopPropagation();
        onClose();
      }
    };
    window.addEventListener('keydown', onKeyDown, true);
    return () => window.removeEventListener('keydown', onKeyDown, true);
  }, [target, onClose]);

  // 雙引擎動態懶載入與生命周期管理（首頁零體積負擔）
  useEffect(() => {
    if (!target || !session || !session.playable || !session.stream_url) return;
    const streamUrl = session.stream_url;
    const isHls = session.strategy !== 'direct';
    const directResumeSec = !isHls && (session.start_sec ?? 0) >= 1 ? Number(session.start_sec) : 0;
    let disposed = false;
    let destroyFn: (() => void) | null = null;

    setPlaybackError(null);
    setLiveStats(null);
    hlsStatsRef.current = { bitrateKbps: null, bandwidthBps: null };
    sampleRef.current = { ts: 0, bytes: null, frames: null, videoEl: null };

    if (activeEngine === 'xgplayer') {
      const container = xgContainerRef.current;
      if (!container) return;
      container.innerHTML = '';

      void (async () => {
        try {
          const [{ default: Player }] = await Promise.all([
            import('xgplayer'),
            import('xgplayer/dist/index.min.css'),
          ]);
          if (disposed) return;

          const plugins: unknown[] = [];
          if (isHls) {
            const hlsMod = await import('xgplayer-hls');
            if (disposed) return;
            const HlsPlugin = hlsMod.default;
            if (HlsPlugin) {
              plugins.push(HlsPlugin);
            }
          }

          const player = new Player({
            el: container,
            url: streamUrl,
            autoplay: true,
            playsinline: true,
            fluid: true,
            lang: 'zh-hk',
            volume: 0.85,
            playbackRate: [0.5, 0.75, 1, 1.25, 1.5, 2],
            pip: true,
            plugins: plugins as never[],
            ...(isHls ? { isLive: false } : {}),
          });

          if (directResumeSec >= 1) {
            let seekApplied = false;
            const applySeek = () => {
              if (disposed || seekApplied) return;
              seekApplied = true;
              try {
                player.currentTime = directResumeSec;
              } catch {
                // 忽略尚未就緒時的跳轉例外
              }
            };
            player.on('loadedmetadata', applySeek);
            player.on('ready', applySeek);
          }

          player.on('error', () => {
            if (!disposed) {
              setPlaybackError('西瓜播放器無法解碼或載入此串流，可嘗試切換為「原生」引擎或重新檢測。');
            }
          });

          destroyFn = () => {
            try {
              player.destroy();
            } catch {
              // 忽略卸載例外
            }
          };
        } catch (err: unknown) {
          if (!disposed) {
            setPlaybackError(
              err instanceof Error
                ? `載入西瓜播放器失敗：${err.message}`
                : '載入西瓜播放器失敗'
            );
          }
        }
      })();
    } else {
      const videoEl = nativeVideoRef.current;
      if (!videoEl) return;

      if (!isHls) {
        let onLoadedMeta: (() => void) | null = null;
        if (directResumeSec >= 1) {
          let seekApplied = false;
          onLoadedMeta = () => {
            if (disposed || seekApplied) return;
            seekApplied = true;
            try {
              videoEl.currentTime = directResumeSec;
            } catch {
              // 忽略跳轉例外
            }
          };
          videoEl.addEventListener('loadedmetadata', onLoadedMeta);
        }
        videoEl.src = streamUrl;
        void videoEl.play().catch(() => {});
        const onErr = () => {
          if (!disposed) {
            setPlaybackError('瀏覽器原生播放器無法解碼此影片，可嘗試重新檢測或切換為「西瓜」引擎。');
          }
        };
        videoEl.addEventListener('error', onErr);
        destroyFn = () => {
          if (onLoadedMeta) videoEl.removeEventListener('loadedmetadata', onLoadedMeta);
          videoEl.removeEventListener('error', onErr);
          videoEl.pause();
          videoEl.removeAttribute('src');
          videoEl.load();
        };
      } else {
        void (async () => {
          try {
            const { default: Hls } = await import('hls.js');
            if (disposed) return;

            if (Hls.isSupported()) {
              const hls = new Hls({
                enableWorker: true,
                lowLatencyMode: false,
                backBufferLength: 90,
              });
              hls.loadSource(streamUrl);
              hls.attachMedia(videoEl);
              hls.on(Hls.Events.MANIFEST_PARSED, () => {
                if (!disposed) {
                  void videoEl.play().catch(() => {});
                }
              });
              hls.on(Hls.Events.FRAG_LOADED, (_evt, data) => {
                if (disposed) return;
                const totalBytes = Number(data.frag?.stats?.total || 0);
                const duration = Number(data.frag?.duration || 0);
                const loadStart = Number(data.frag?.stats?.loading?.start || 0);
                const loadEnd = Number(data.frag?.stats?.loading?.end || 0);
                const loadMs = loadEnd > loadStart ? loadEnd - loadStart : 0;
                const nextBitrateKbps =
                  totalBytes > 0 && duration > 0 ? (totalBytes * 8) / 1000 / duration : null;
                const nextBandwidthBps =
                  totalBytes > 0 && loadMs > 0 ? (totalBytes * 1000) / loadMs : null;
                hlsStatsRef.current = {
                  bitrateKbps: nextBitrateKbps ?? hlsStatsRef.current.bitrateKbps,
                  bandwidthBps: nextBandwidthBps ?? hlsStatsRef.current.bandwidthBps,
                };
              });
              hls.on(Hls.Events.ERROR, (_evt, data) => {
                if (data.fatal && !disposed) {
                  setPlaybackError('HLS 串流載入失敗（原生引擎），可嘗試重新檢測或切換引擎。');
                }
              });
              destroyFn = () => {
                try {
                  hls.destroy();
                } catch {
                  // 忽略卸載例外
                }
                videoEl.pause();
                videoEl.removeAttribute('src');
                videoEl.load();
              };
            } else if (videoEl.canPlayType('application/vnd.apple.mpegurl')) {
              videoEl.src = streamUrl;
              void videoEl.play().catch(() => {});
              destroyFn = () => {
                videoEl.pause();
                videoEl.removeAttribute('src');
                videoEl.load();
              };
            } else {
              setPlaybackError('目前瀏覽器不支援 HLS 播放。');
            }
          } catch (err: unknown) {
            if (!disposed) {
              setPlaybackError(
                err instanceof Error ? `載入 hls.js 失敗：${err.message}` : '載入 hls.js 失敗'
              );
            }
          }
        })();
      }
    }

    return () => {
      disposed = true;
      if (destroyFn) destroyFn();
    };
  }, [target, session, activeEngine]);

  // 每秒取樣即時解碼位元率、幀率、掉幀與緩衝秒數
  useEffect(() => {
    if (!target || !session?.playable || playbackError) return;

    const timer = window.setInterval(() => {
      const videoEl = (
        activeEngine === 'xgplayer'
          ? xgContainerRef.current?.querySelector('video')
          : nativeVideoRef.current
      ) as ChromiumVideoElement | null;
      if (!videoEl) return;

      const now = performance.now();
      const bufferAheadSec = getBufferAheadSec(videoEl);
      const quality =
        typeof videoEl.getVideoPlaybackQuality === 'function'
          ? videoEl.getVideoPlaybackQuality()
          : null;
      const totalFrames = quality ? quality.totalVideoFrames : null;
      const droppedFrames = quality ? quality.droppedVideoFrames : null;

      const videoBytes =
        typeof videoEl.webkitVideoDecodedByteCount === 'number'
          ? videoEl.webkitVideoDecodedByteCount
          : null;
      const audioBytes =
        typeof videoEl.webkitAudioDecodedByteCount === 'number'
          ? videoEl.webkitAudioDecodedByteCount
          : 0;
      const decodedBytes = videoBytes !== null ? videoBytes + audioBytes : null;

      const prev = sampleRef.current;
      let nextDecodedBitrateKbps: number | null = null;
      let nextLiveFps: number | null = null;

      if (prev.videoEl !== videoEl) {
        sampleRef.current = { ts: now, bytes: decodedBytes, frames: totalFrames, videoEl };
      } else {
        const dtSec = (now - prev.ts) / 1000;
        if (dtSec >= 0.4) {
          if (decodedBytes !== null && prev.bytes !== null && decodedBytes > prev.bytes) {
            nextDecodedBitrateKbps = ((decodedBytes - prev.bytes) * 8) / 1000 / dtSec;
          }
          if (totalFrames !== null && prev.frames !== null && totalFrames > prev.frames) {
            nextLiveFps = (totalFrames - prev.frames) / dtSec;
          }
          sampleRef.current = { ts: now, bytes: decodedBytes, frames: totalFrames, videoEl };
        }
      }

      const hlsBitrate = hlsStatsRef.current.bitrateKbps;
      const hlsBandwidth = hlsStatsRef.current.bandwidthBps;
      const paused = videoEl.paused;

      setLiveStats((old) => {
        let bitrateKbps = old?.bitrateKbps ?? null;
        let bitrateSource: LivePlaybackStats['bitrateSource'] = old?.bitrateSource ?? null;

        if (nextDecodedBitrateKbps !== null && nextDecodedBitrateKbps > 0) {
          bitrateKbps = nextDecodedBitrateKbps;
          bitrateSource = 'decoded';
        } else if (bitrateSource !== 'decoded' && hlsBitrate !== null && hlsBitrate > 0) {
          bitrateKbps = hlsBitrate;
          bitrateSource = 'hls';
        } else if (paused && old?.bitrateKbps) {
          bitrateKbps = old.bitrateKbps;
        }

        const liveFps =
          nextLiveFps !== null && nextLiveFps > 0 ? nextLiveFps : old?.liveFps ?? null;

        return {
          bitrateKbps,
          bitrateSource,
          hlsBandwidthBps: hlsBandwidth ?? old?.hlsBandwidthBps ?? null,
          liveFps,
          totalFrames,
          droppedFrames,
          bufferAheadSec,
          renderWidth: videoEl.videoWidth > 0 ? videoEl.videoWidth : old?.renderWidth ?? null,
          renderHeight: videoEl.videoHeight > 0 ? videoEl.videoHeight : old?.renderHeight ?? null,
          paused,
        };
      });
    }, 1000);

    return () => window.clearInterval(timer);
  }, [target, session?.playable, playbackError, activeEngine]);

  if (!target) return null;

  const streamInfo = session?.stream_info;
  const codecSummary = buildCodecSummary(streamInfo);
  const pillBitrate = formatBitrate(liveStats?.bitrateKbps ?? streamInfo?.bitrate_kbps);
  const pillFps = formatFps(liveStats?.liveFps ?? streamInfo?.fps);
  const bufferAheadLabel = `${Math.round(liveStats?.bufferAheadSec ?? 0)}s`;
  const droppedCount = liveStats?.droppedFrames ?? 0;
  const totalCount = liveStats?.totalFrames ?? null;
  const dropRatio =
    totalCount && totalCount > 0 ? `${((droppedCount / totalCount) * 100).toFixed(2)}%` : null;
  const sourceResolution =
    streamInfo?.width && streamInfo?.height ? `${streamInfo.width}×${streamInfo.height}` : '-';
  const renderResolution =
    liveStats?.renderWidth && liveStats?.renderHeight
      ? `${liveStats.renderWidth}×${liveStats.renderHeight}`
      : '-';
  const videoCodecDetail =
    [streamInfo?.video_codec?.toUpperCase(), streamInfo?.video_profile, streamInfo?.pix_fmt]
      .filter(Boolean)
      .join(' · ') || '-';
  const audioCodecDetail =
    [
      streamInfo?.audio_codec?.toUpperCase(),
      streamInfo?.audio_channels ? formatChannels(streamInfo.audio_channels) : null,
      streamInfo?.audio_sample_rate ? formatSampleRate(streamInfo.audio_sample_rate) : null,
    ]
      .filter(Boolean)
      .join(' · ') || '-';
  const containerDetail =
    [
      streamInfo?.container_format ? streamInfo.container_format.split(',')[0].toUpperCase() : null,
      streamInfo?.size_bytes ? formatBytes(streamInfo.size_bytes) : null,
    ]
      .filter(Boolean)
      .join(' · ') || '-';
  const liveBitrateTag =
    liveStats?.bitrateSource === 'decoded'
      ? '解碼'
      : liveStats?.bitrateSource === 'hls'
        ? 'HLS'
        : null;
  const strategy = session?.strategy;
  const strategyTone =
    strategy === 'direct'
      ? 'bg-stock-soft text-stock dark:bg-stock-soft dark:text-stock'
      : strategy === 'remux_hls'
        ? 'bg-accent-soft text-accent dark:bg-accent-soft dark:text-accent'
        : strategy === 'transcode_gpu_hls'
          ? 'bg-ltx-soft text-ltx dark:bg-ltx-soft dark:text-ltx'
          : strategy === 'transcode_cpu_hls'
            ? 'bg-gold-soft text-gold dark:bg-gold-soft dark:text-gold'
            : 'bg-danger-soft text-danger dark:bg-danger-soft dark:text-danger';

  const handleSwitchEngine = (next: PlayerEngine) => {
    setActiveEngine(next);
    onChangeEngine(next);
  };

  const otherEngine: PlayerEngine = activeEngine === 'xgplayer' ? 'native' : 'xgplayer';
  const showUnsupported =
    (!loading && session && !session.playable) || (!loading && Boolean(playbackError));

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label={`線上播放 ${target.filename}`}
      className="fixed inset-0 z-50 flex items-center justify-center bg-canvas/80 p-2 backdrop-blur-md dark:bg-canvas/85 sm:p-4"
      onClick={onClose}
    >
      <div
        onClick={(e) => e.stopPropagation()}
        className="flex max-h-[94dvh] w-full max-w-5xl flex-col overflow-hidden rounded-theme-card border border-hairline bg-surface shadow-2xl dark:border-hairline dark:bg-surface"
      >
        {/* 頂部溫潤治癒標頭列 */}
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-hairline px-4 py-3 dark:border-hairline sm:px-5">
          <div className="flex min-w-0 flex-1 flex-wrap items-center gap-2">
            {target.canonical_code && (
              <span className="shrink-0 rounded-theme-pill border border-accent/40 bg-accent-soft px-2.5 py-0.5 font-mono text-[11px] font-semibold text-accent dark:border-accent/40 dark:bg-accent-soft dark:text-accent">
                {target.canonical_code}
              </span>
            )}
            <span className="truncate font-mono text-xs font-medium text-ink dark:text-ink">
              {target.filename}
            </span>
            {session && (
              <span
                className={`inline-flex shrink-0 items-center gap-1 rounded-theme-pill px-2 py-0.5 text-[10px] font-semibold ${strategyTone}`}
              >
                {strategy === 'transcode_gpu_hls' && <Zap className="h-3 w-3" />}
                {strategy === 'transcode_cpu_hls' && <Cpu className="h-3 w-3" />}
                {strategy === 'direct' && <Play className="h-3 w-3" />}
                {strategy === 'remux_hls' && <Film className="h-3 w-3" />}
                <span>{session.mode_label}</span>
              </span>
            )}
            {codecSummary && (
              <span className="hidden rounded-theme-pill bg-subtle px-2 py-0.5 font-mono text-[10px] text-ink-muted dark:bg-subtle dark:text-ink-muted sm:inline-block">
                {codecSummary}
              </span>
            )}
            {session?.playable && !playbackError && (
              <button
                type="button"
                onClick={() => setShowStats((prev) => !prev)}
                aria-pressed={showStats}
                aria-label={showStats ? '隱藏詳細串流統計' : '顯示詳細串流統計'}
                title="點擊切換詳細播放統計（Stats for Nerds）"
                className={`hidden shrink-0 items-center gap-1.5 rounded-theme-pill border px-2 py-0.5 font-mono text-[10px] tabular-nums transition-colors sm:inline-flex ${
                  showStats
                    ? 'border-accent/50 bg-accent-soft text-accent dark:border-accent/50 dark:bg-accent-soft dark:text-accent'
                    : 'border-hairline/70 bg-subtle text-ink-muted hover:border-accent/40 hover:text-ink dark:border-hairline/70 dark:bg-subtle dark:text-ink-muted'
                }`}
              >
                <Activity className="h-3 w-3 shrink-0" />
                <span>
                  {pillBitrate} · {pillFps} · 緩衝 {bufferAheadLabel}
                  {droppedCount > 0 && (
                    <span className="text-danger dark:text-danger"> · 掉幀 {droppedCount}</span>
                  )}
                </span>
              </button>
            )}
          </div>

          <div className="flex shrink-0 items-center gap-2">
            {/* 雙引擎即時切換開關（西瓜 / 原生） */}
            <div
              role="group"
              aria-label="切換播放器引擎"
              className="flex items-center rounded-theme-pill border border-hairline bg-subtle p-0.5 dark:border-hairline dark:bg-subtle"
            >
              <button
                type="button"
                onClick={() => handleSwitchEngine('xgplayer')}
                className={`rounded-theme-pill px-2.5 py-1 text-[11px] font-semibold transition-all ${
                  activeEngine === 'xgplayer'
                    ? 'bg-accent text-white shadow-sm dark:bg-accent dark:text-canvas'
                    : 'text-ink-muted hover:text-ink dark:text-ink-muted dark:hover:text-ink'
                }`}
              >
                西瓜
              </button>
              <button
                type="button"
                onClick={() => handleSwitchEngine('native')}
                className={`rounded-theme-pill px-2.5 py-1 text-[11px] font-semibold transition-all ${
                  activeEngine === 'native'
                    ? 'bg-accent text-white shadow-sm dark:bg-accent dark:text-canvas'
                    : 'text-ink-muted hover:text-ink dark:text-ink-muted dark:hover:text-ink'
                }`}
              >
                原生
              </button>
            </div>

            <button
              type="button"
              onClick={onClose}
              aria-label="關閉播放器"
              className="tactile-press flex h-8 w-8 items-center justify-center rounded-theme-pill border border-hairline bg-subtle text-ink-muted hover:text-ink dark:border-hairline dark:bg-subtle dark:text-ink-muted"
            >
              <X className="h-4 w-4" />
            </button>
          </div>
        </div>

        {/* 播放視口區 */}
        <div className="relative flex min-h-[260px] w-full flex-1 items-center justify-center bg-canvas p-2 sm:min-h-[380px] sm:p-3 dark:bg-canvas">
          {loading && (
            <div className="flex flex-col items-center gap-2.5 py-16 text-xs text-ink-muted dark:text-ink-muted">
              <Loader2 className="h-7 w-7 animate-spin text-accent dark:text-accent" />
              <span>正在分析影片編碼並準備串流…</span>
            </div>
          )}

          {showUnsupported && (
            <div className="mx-auto flex w-full max-w-md flex-col items-center gap-3 rounded-theme-card border border-hairline bg-surface p-6 text-center shadow-theme-card dark:border-hairline dark:bg-surface">
              <div className="flex h-12 w-12 items-center justify-center rounded-full bg-danger-soft text-danger dark:bg-danger-soft dark:text-danger">
                <AlertCircle className="h-6 w-6" />
              </div>
              <h3 className="font-display text-base font-bold text-ink dark:text-ink">
                此影片暫不支援線上播放
              </h3>
              <p className="text-xs leading-relaxed text-ink-muted dark:text-ink-muted">
                {playbackError || session?.reason || '影片格式或編碼無法於瀏覽器中播放。'}
              </p>
              {session?.log_file && (
                <div className="rounded-theme-pill border border-hairline bg-subtle px-3 py-1 font-mono text-[10px] text-ink-muted dark:border-hairline dark:bg-subtle dark:text-ink-muted">
                  除錯紀錄：{session.log_file}
                </div>
              )}
              <div className="mt-1 flex flex-wrap items-center justify-center gap-2">
                <button
                  type="button"
                  onClick={() => {
                    setQuality('original');
                    void loadSession(target.file_id, {
                      forceReprobe: true,
                      quality: 'original',
                      startSec: 0,
                    });
                  }}
                  className="tactile-press inline-flex items-center gap-1.5 rounded-theme-pill border border-hairline bg-subtle px-3.5 py-1.5 text-xs font-medium text-ink shadow-theme-btn hover:border-accent dark:border-hairline dark:bg-subtle dark:text-ink"
                >
                  <RefreshCw className="h-3.5 w-3.5" />
                  <span>重新檢測</span>
                </button>
                {quality !== 'original' && (
                  <button
                    type="button"
                    onClick={() => {
                      setQuality('original');
                      void loadSession(target.file_id, {
                        forceReprobe: false,
                        quality: 'original',
                        startSec: 0,
                      });
                    }}
                    className="tactile-press inline-flex items-center gap-1.5 rounded-theme-pill border border-accent/40 bg-accent-soft px-3.5 py-1.5 text-xs font-semibold text-accent shadow-theme-btn dark:border-accent/40 dark:bg-accent-soft dark:text-accent"
                  >
                    <span>改回原畫</span>
                  </button>
                )}
                {session?.playable && (
                  <button
                    type="button"
                    onClick={() => handleSwitchEngine(otherEngine)}
                    className="tactile-press inline-flex items-center gap-1.5 rounded-theme-pill bg-accent px-3.5 py-1.5 text-xs font-semibold text-white shadow-theme-btn dark:bg-accent dark:text-canvas"
                  >
                    <span>改用「{otherEngine === 'xgplayer' ? '西瓜' : '原生'}」引擎</span>
                  </button>
                )}
              </div>
            </div>
          )}

          {!loading && session?.playable && !playbackError && (
            <div className="relative w-full overflow-hidden rounded-theme-media border border-hairline bg-canvas dark:border-hairline dark:bg-canvas">
              {showStats && (
                <div
                  role="region"
                  aria-label="詳細串流統計"
                  className="absolute left-3 top-3 z-20 w-[min(calc(100%-1.5rem),368px)] rounded-2xl border border-hairline/80 bg-surface/85 p-3.5 text-ink shadow-xl backdrop-blur-md dark:border-hairline/80 dark:bg-surface/85 dark:text-ink sm:left-4 sm:top-4"
                >
                  <div className="mb-2 flex items-center justify-between gap-2 border-b border-hairline/60 pb-1.5 dark:border-hairline/60">
                    <div className="flex items-center gap-1.5 text-[11px] font-semibold text-ink dark:text-ink">
                      <Activity className="h-3.5 w-3.5 text-accent dark:text-accent" />
                      <span>詳細串流統計</span>
                    </div>
                    <button
                      type="button"
                      onClick={() => setShowStats(false)}
                      aria-label="關閉詳細串流統計"
                      className="flex h-5 w-5 items-center justify-center rounded-full text-ink-muted hover:bg-subtle hover:text-ink dark:text-ink-muted dark:hover:bg-subtle dark:hover:text-ink"
                    >
                      <X className="h-3.5 w-3.5" />
                    </button>
                  </div>
                  <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 font-mono text-[10.5px] leading-relaxed tabular-nums">
                    <dt className="text-ink-muted dark:text-ink-muted">即時 / 來源碼率</dt>
                    <dd className="truncate text-right text-ink dark:text-ink">
                      {formatBitrate(liveStats?.bitrateKbps)}
                      {liveBitrateTag ? ` (${liveBitrateTag})` : ''} /{' '}
                      {formatBitrate(streamInfo?.bitrate_kbps)}
                    </dd>
                    <dt className="text-ink-muted dark:text-ink-muted">即時 / 來源幀率</dt>
                    <dd className="truncate text-right text-ink dark:text-ink">
                      {formatFps(liveStats?.liveFps)} / {formatFps(streamInfo?.fps)}
                    </dd>
                    <dt className="text-ink-muted dark:text-ink-muted">掉幀 / 總幀數</dt>
                    <dd
                      className={`truncate text-right ${
                        droppedCount > 0 ? 'text-danger dark:text-danger' : 'text-ink dark:text-ink'
                      }`}
                    >
                      {formatNumber(droppedCount)} /{' '}
                      {totalCount !== null ? formatNumber(totalCount) : '-'}
                      {dropRatio ? ` (${dropRatio})` : ''}
                    </dd>
                    <dt className="text-ink-muted dark:text-ink-muted">緩衝 / HLS 頻寬</dt>
                    <dd className="truncate text-right text-ink dark:text-ink">
                      {(liveStats?.bufferAheadSec ?? 0).toFixed(1)}s /{' '}
                      {formatBandwidthMBs(liveStats?.hlsBandwidthBps)}
                    </dd>
                    <dt className="text-ink-muted dark:text-ink-muted">原始 / 播放解析度</dt>
                    <dd className="truncate text-right text-ink dark:text-ink">
                      {sourceResolution} / {renderResolution}
                    </dd>
                    <dt className="text-ink-muted dark:text-ink-muted">視訊編碼</dt>
                    <dd className="truncate text-right text-ink dark:text-ink">{videoCodecDetail}</dd>
                    <dt className="text-ink-muted dark:text-ink-muted">音訊編碼</dt>
                    <dd className="truncate text-right text-ink dark:text-ink">{audioCodecDetail}</dd>
                    <dt className="text-ink-muted dark:text-ink-muted">容器 / 檔案大小</dt>
                    <dd className="truncate text-right text-ink dark:text-ink">{containerDetail}</dd>
                    <dt className="text-ink-muted dark:text-ink-muted">串流 / 引擎 / 快取</dt>
                    <dd className="truncate text-right text-ink dark:text-ink">
                      {session.mode_label} · {activeEngine === 'xgplayer' ? '西瓜' : '原生'} ·{' '}
                      {session.cache_hit ? '命中' : '新建'}
                    </dd>
                  </dl>
                </div>
              )}
              {activeEngine === 'xgplayer' ? (
                <div ref={xgContainerRef} className="w-full" />
              ) : (
                <video
                  ref={nativeVideoRef}
                  controls
                  playsInline
                  className="aspect-video max-h-[76dvh] w-full bg-canvas object-contain"
                />
              )}
            </div>
          )}
        </div>

        {/* 底部精簡資訊列 */}
        {session && session.playable && (
          <div className="flex flex-wrap items-center justify-between gap-2 border-t border-hairline/70 px-4 py-2 text-[11px] text-ink-muted dark:border-hairline/70 dark:text-ink-muted sm:px-5">
            <span className="font-mono">
              引擎：{activeEngine === 'xgplayer' ? '西瓜 (xgplayer)' : '原生 (hls.js)'}
              {session.cache_hit ? ' · 已命中編碼快取' : ' · 已建立編碼快取'}
              {session.strategy !== 'direct' && (session.start_sec ?? 0) >= 1
                ? ` · 自 ${formatClockSec(Number(session.start_sec))} 續播`
                : ''}
            </span>
            <div className="flex flex-wrap items-center gap-2">
              <div className="flex flex-wrap items-center gap-2 sm:hidden">
                {codecSummary && <span className="font-mono">{codecSummary}</span>}
                {!playbackError && (
                  <button
                    type="button"
                    onClick={() => setShowStats((prev) => !prev)}
                    aria-pressed={showStats}
                    className={`inline-flex items-center gap-1 rounded-theme-pill border px-2 py-0.5 font-mono text-[10px] tabular-nums transition-colors ${
                      showStats
                        ? 'border-accent/50 bg-accent-soft text-accent dark:border-accent/50 dark:bg-accent-soft dark:text-accent'
                        : 'border-hairline bg-subtle text-ink-muted dark:border-hairline dark:bg-subtle dark:text-ink-muted'
                    }`}
                  >
                    <Activity className="h-3 w-3 shrink-0" />
                    <span>
                      {pillBitrate} · {pillFps}
                    </span>
                  </button>
                )}
              </div>
              <div
                role="group"
                aria-label="切換串流畫質"
                className="flex shrink-0 items-center rounded-theme-pill border border-hairline bg-subtle p-0.5 dark:border-hairline dark:bg-subtle"
              >
                {QUALITY_OPTIONS.map((opt) => {
                  const srcH = streamInfo?.height ?? null;
                  const disabled =
                    loading ||
                    (opt.minHeight !== null && srcH !== null && srcH < opt.minHeight);
                  const active = quality === opt.id;
                  const title =
                    opt.minHeight !== null && srcH !== null && srcH < opt.minHeight
                      ? `來源解析度低於 ${opt.label}`
                      : `切換為${opt.label}串流`;
                  return (
                    <button
                      key={opt.id}
                      type="button"
                      disabled={disabled}
                      title={title}
                      aria-pressed={active}
                      onClick={() => {
                        if (opt.id === quality || loading) return;
                        const videoEl =
                          activeEngine === 'xgplayer'
                            ? xgContainerRef.current?.querySelector('video')
                            : nativeVideoRef.current;
                        const baseOffset =
                          session?.strategy !== 'direct' ? Number(session?.start_sec ?? 0) : 0;
                        const resumeSec = Math.max(
                          0,
                          baseOffset + Number(videoEl?.currentTime ?? 0)
                        );
                        setQuality(opt.id);
                        void loadSession(target.file_id, {
                          forceReprobe: false,
                          quality: opt.id,
                          startSec: resumeSec,
                        });
                      }}
                      className={`rounded-theme-pill px-2.5 py-0.5 text-[11px] font-semibold transition-all ${
                        active
                          ? 'bg-accent text-white shadow-sm dark:bg-accent dark:text-canvas'
                          : disabled
                            ? 'cursor-not-allowed text-ink-muted opacity-40 dark:text-ink-muted'
                            : 'text-ink-muted hover:text-ink dark:text-ink-muted dark:hover:text-ink'
                      }`}
                    >
                      {opt.label}
                    </button>
                  );
                })}
              </div>
            </div>
          </div>
        )}
      </div>
    </div>
  );
};

export default VideoPlayerModal;
