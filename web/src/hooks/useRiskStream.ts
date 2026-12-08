import { useEffect, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { getStreamUrl } from "../lib/api";

export function useRiskStream() {
  const queryClient = useQueryClient();
  const [connected, setConnected] = useState(false);
  const [lastEventAt, setLastEventAt] = useState<Date>(new Date());

  useEffect(() => {
    let es: EventSource | null = null;
    let retryTimer: ReturnType<typeof setTimeout> | null = null;

    const connect = () => {
      try {
        es = new EventSource(getStreamUrl());
        es.onopen = () => setConnected(true);
        es.addEventListener("update", () => {
          setLastEventAt(new Date());
          void queryClient.invalidateQueries({ queryKey: ["heatmap"] });
          void queryClient.invalidateQueries({ queryKey: ["alerts"] });
          void queryClient.invalidateQueries({ queryKey: ["oracles"] });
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
  }, [queryClient]);

  return { connected, lastEventAt };
}
