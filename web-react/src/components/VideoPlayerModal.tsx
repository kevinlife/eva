import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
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
import type {
  MediaStreamInfo,
  PlayMediaTarget,
  PlaySessionResponse,
  PlayerEngine,
} from '../types/eva';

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

  const sessionIdRef = useRef<string | null>(null);
  const xgContainerRef = useRef<HTMLDivElement | null>(null);
  const nativeVideoRef = useRef<HTMLVideoElement | null>(null);
  const onStreamProbedRef = useRef(onStreamProbed);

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
    async (fileId: number, forceReprobe = false) => {
      releaseActiveSession();
      setSession(null);
      setPlaybackError(null);
      setLoading(true);
      try {
        const res = await createPlaySession(fileId, forceReprobe);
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

  // 開啟／切換影片時建立播放工作階段，關閉時回收後端 FFmpeg 進程與暫存檔
  useEffect(() => {
    if (!target) {
      releaseActiveSession();
      setSession(null);
      setPlaybackError(null);
      setLoading(false);
      return;
    }
    void loadSession(target.file_id, false);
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
    let disposed = false;
    let destroyFn: (() => void) | null = null;

    setPlaybackError(null);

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
        videoEl.src = streamUrl;
        void videoEl.play().catch(() => {});
        const onErr = () => {
          if (!disposed) {
            setPlaybackError('瀏覽器原生播放器無法解碼此影片，可嘗試重新檢測或切換為「西瓜」引擎。');
          }
        };
        videoEl.addEventListener('error', onErr);
        destroyFn = () => {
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

  if (!target) return null;

  const codecSummary = buildCodecSummary(session?.stream_info);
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
                  onClick={() => void loadSession(target.file_id, true)}
                  className="tactile-press inline-flex items-center gap-1.5 rounded-theme-pill border border-hairline bg-subtle px-3.5 py-1.5 text-xs font-medium text-ink shadow-theme-btn hover:border-accent dark:border-hairline dark:bg-subtle dark:text-ink"
                >
                  <RefreshCw className="h-3.5 w-3.5" />
                  <span>重新檢測</span>
                </button>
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
            <div className="w-full overflow-hidden rounded-theme-media border border-hairline bg-canvas dark:border-hairline dark:bg-canvas">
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
            </span>
            {codecSummary && <span className="font-mono sm:hidden">{codecSummary}</span>}
          </div>
        )}
      </div>
    </div>
  );
};

export default VideoPlayerModal;
