import { useEffect, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { getStreamUrl, type DataMode } from "../lib/api";

export function useRiskStream(dataMode: DataMode) {
  const queryClient = useQueryClient();
  const [connected, setConnected] = useState(false);
  const [lastEventAt, setLastEventAt] = useState<Date>(new Date());

  useEffect(() => {
    let es: EventSource | null = null;
    let retryTimer: ReturnType<typeof setTimeout> | null = null;
    setConnected(false);

    const connect = () => {
      try {
        es = new EventSource(getStreamUrl(dataMode));
        es.onopen = () => setConnected(true);
        es.addEventListener("update", () => {
          setLastEventAt(new Date());
          void queryClient.invalidateQueries({ queryKey: ["heatmap", dataMode] });
          void queryClient.invalidateQueries({ queryKey: ["alerts", dataMode] });
          void queryClient.invalidateQueries({ queryKey: ["oracles", dataMode] });
        });
        es.addEventListener("heartbeat", () => {
          setConnected(true);
          setLastEventAt(new Date());
        });
        es.onerror = () => {
          setConnected(false);
          es?.close();
          retryTimer = setTimeout(connect, 4000);
        };
      } catch {
        setConnected(false);
      }
    };

    connect();
    return () => {
      es?.close();
      if (retryTimer) clearTimeout(retryTimer);
    };
  }, [dataMode, queryClient]);

  return { connected, lastEventAt };
}
