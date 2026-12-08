const RPC_KEY_RE =
  /(https?:\/\/[^\s"']+\/v2\/)([A-Za-z0-9_-]{6,})|(wss?:\/\/[^\s"']+\/v2\/)([A-Za-z0-9_-]{6,})|([?&](?:api_?key|apikey|token|key)=)([^&\s"']+)/gi;

export function redactRpcUrl(input: string): string {
  return input.replace(RPC_KEY_RE, (_m, g1, _g2, g3, _g4, g5) => {
    if (g1) return `${g1}***`;
    if (g3) return `${g3}***`;
    return `${g5 ?? ""}***`;
  });
}
