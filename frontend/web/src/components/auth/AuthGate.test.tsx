import { render, screen } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
const router = vi.hoisted(() => ({ replace: vi.fn() }));
const auth = vi.hoisted(() => ({ authClient: null as object | null }));
const session = vi.hoisted(() => ({
  value: { user: null as object | null, isPending: false },
}));
vi.mock("next/navigation", () => ({ useRouter: () => router }));
vi.mock("@/lib/api/auth", () => auth);
vi.mock("@/hooks/useAuth", () => ({ useAuth: () => session.value }));
import { AuthGate } from "./AuthGate";
beforeEach(() => {
  vi.clearAllMocks();
  auth.authClient = null;
  session.value = { user: null, isPending: false };
});
it("opens the workspace without sign-in when Neon Auth is not set", () => {
  session.value = { user: null, isPending: true };
  render(<AuthGate>workspace</AuthGate>);
  expect(screen.queryByText("workspace")).not.toBeNull();
  expect(router.replace).not.toHaveBeenCalled();
});
it("sends a signed-out visitor to sign in when Neon Auth is set", () => {
  auth.authClient = {};
  render(<AuthGate>workspace</AuthGate>);
  expect(screen.queryByText("workspace")).toBeNull();
  expect(router.replace).toHaveBeenCalledWith("/sign-in");
});
it("opens the workspace for a signed-in account", () => {
  auth.authClient = {};
  session.value = { user: { id: "user-1" }, isPending: false };
  render(<AuthGate>workspace</AuthGate>);
  expect(screen.queryByText("workspace")).not.toBeNull();
});
