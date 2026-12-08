export interface GlossaryEntry {
  id: string;
  term: string;
  short: string;
  detail: string;
  example: string;
}

export const GLOSSARY: Record<string, GlossaryEntry> = {
  "health-factor": {
    id: "health-factor",
    term: "Health Factor",
    short: "A safety score for a loan. Above 1.5 is comfortable; below 1.0 means the loan can be liquidated.",
    detail:
      "Health Factor compares your collateral's liquidation value to your borrowed debt. As collateral prices fall or interest grows, your Health Factor drops toward 1.0.",
    example: "If you deposit $15,000 of ETH (80% threshold) and borrow $8,000, your Health Factor is (15,000 × 0.80) / 8,000 = 1.50.",
  },
  liquidation: {
    id: "liquidation",
    term: "Liquidation",
    short: "Automatic sale of a borrower's collateral when their loan becomes too risky (Health Factor below 1.0).",
    detail:
      "Lending protocols use liquidators to repay part of an undercollateralized debt in exchange for discounted collateral, keeping lenders whole.",
    example: "If ETH drops 25% and pushes a borrower's Health Factor to 0.96, a liquidator repays debt and claims collateral plus a ~5% bonus.",
  },
  "bad-debt": {
    id: "bad-debt",
    term: "Bad Debt",
    short: "Unpaid debt left behind when collateral loses value faster than liquidators can sell it.",
    detail:
      "When collateral value falls below the debt owed plus liquidation bonus, the protocol absorbs a shortfall called bad debt.",
    example: "If a vault holds $95,000 of collateral against $100,000 of debt, $5,000 of bad debt remains.",
  },
  oracle: {
    id: "oracle",
    term: "Oracle",
    short: "A price feed that tells smart contracts the current USD value of tokens like ETH or WBTC.",
    detail:
      "Protocols rely on oracles (such as Chainlink) to calculate Health Factors. If an oracle goes stale or diverges from live DEX prices, liquidations can misfire.",
    example: "An ETH/USD oracle with a 1-hour heartbeat updates whenever price moves 1% or 3,600 seconds pass.",
  },
  ltv: {
    id: "ltv",
    term: "LTV",
    short: "Loan-to-Value: the percentage of your collateral's value that you have borrowed.",
    detail:
      "Higher LTV means less cushion against price drops. Each asset also has a Liquidation Threshold (LT) slightly above its max borrowable LTV.",
    example: "Borrowing $6,000 against $10,000 of ETH is a 60% LTV.",
  },
  utilization: {
    id: "utilization",
    term: "Utilization",
    short: "The share of supplied pool funds currently borrowed by users.",
    detail:
      "Very high utilization (>90%) means depositors may temporarily struggle to withdraw until borrowers repay or interest rates spike.",
    example: "If a pool has $100M supplied and $75M borrowed, utilization is 75%.",
  },
  slippage: {
    id: "slippage",
    term: "Slippage",
    short: "How much a large sell order pushes down the market price on a decentralized exchange.",
    detail:
      "During a liquidation cascade, selling millions of dollars of seized collateral into thin DEX pools causes extra price drops.",
    example: "Selling $10M of a token into a $20M pool causes much higher slippage than selling into a $200M pool.",
  },
  twap: {
    id: "twap",
    term: "TWAP",
    short: "Time-Weighted Average Price: an average token price over a recent window to smooth out brief spikes.",
    detail:
      "Comparing an oracle's spot price against a DEX TWAP helps spot flash-loan manipulation or sudden liquidity dislocations.",
    example: "A 30-minute TWAP ignores a single-block flash-loan wick.",
  },
  whale: {
    id: "whale",
    term: "Whale",
    short: "A single borrower holding a very large share of a lending market's total debt.",
    detail:
      "If one whale holds 30%+ of a pool's debt and approaches liquidation, their sell pressure can affect the entire market.",
    example: "Top-5 borrower share and HHI (Herfindahl-Hirschman Index) measure whale concentration.",
  },
};

export const GLOSSARY_LIST: GlossaryEntry[] = Object.values(GLOSSARY);
