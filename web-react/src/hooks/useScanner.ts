import { useCallback, useEffect, useState } from 'react';
import { fetchScannerStatus, triggerNasScan } from '../api/client';
import type { ScannerStatusResponse } from '../types/eva';

export function useScanner(onCompleted?: () => void) {
  const [status, setStatus] = useState<ScannerStatusResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const refreshStatus = useCallback(async () => {
    setLoading(true);
    try {
      const data = await fetchScannerStatus();
      setStatus(data);
      setError(null);
      return data;
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : '無法讀取掃描狀態');
      return null;
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (!status?.running) return;
    const timer = window.setInterval(async () => {
      const next = await refreshStatus();
      if (next && !next.running && onCompleted) {
        onCompleted();
      }
    }, 1000);
    return () => window.clearInterval(timer);
  }, [status?.running, refreshStatus, onCompleted]);

  const startScan = useCallback(
    async (opts: { readonly dry_run: boolean; readonly backfill_hash: boolean }) => {
      setSubmitting(true);
      setError(null);
      try {
        await triggerNasScan({
          dry_run: opts.dry_run,
          compute_quick_hash_on_backfill: opts.backfill_hash,
          sync: false,
        });
        await refreshStatus();
      } catch (err: unknown) {
        setError(err instanceof Error ? err.message : '無法啟動掃描任務');
        throw err;
      } finally {
        setSubmitting(false);
      }
    },
    [refreshStatus]
  );

  return {
    status,
    loading,
    submitting,
    error,
    refreshStatus,
    startScan,
  };
}
