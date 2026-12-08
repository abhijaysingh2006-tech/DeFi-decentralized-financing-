import { createContext, useContext, useState, type ReactNode } from "react";

export type UserMode = "beginner" | "advanced";

interface UserModeContextValue {
  mode: UserMode;
  setMode: (mode: UserMode) => void;
  isAdvanced: boolean;
}

const UserModeContext = createContext<UserModeContextValue>({
  mode: "beginner",
  setMode: () => {},
  isAdvanced: false,
});

export function UserModeProvider({ children }: { children: ReactNode }) {
  const [mode, setModeState] = useState<UserMode>(() => {
    const saved = localStorage.getItem("defi_risk_user_mode");
    return saved === "advanced" ? "advanced" : "beginner";
  });

  const setMode = (next: UserMode) => {
    localStorage.setItem("defi_risk_user_mode", next);
    setModeState(next);
  };

  return (
    <UserModeContext.Provider value={{ mode, setMode, isAdvanced: mode === "advanced" }}>
      {children}
    </UserModeContext.Provider>
  );
}

export function useUserMode() {
  return useContext(UserModeContext);
}
