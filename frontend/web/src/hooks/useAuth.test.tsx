import { act, renderHook, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
const router = vi.hoisted(() => ({ replace: vi.fn() }));
const neon = vi.hoisted(() => ({
  getSession: vi.fn(),
  signIn: { email: vi.fn() },
  signUp: { email: vi.fn() },
}));
const auth = vi.hoisted(() => ({
  authClient: null as object | null,
  clearToken: vi.fn(),
  getMe: vi.fn(),
  logout: vi.fn(),
  setNeonSignedIn: vi.fn(),
}));
vi.mock("next/navigation", () => ({ useRouter: () => router }));
vi.mock("@/lib/api/auth", () => auth);
import { AuthProvider, useAuth } from "./useAuth";
import { ApiError } from "@/lib/api/client";
const user = {
  id: "user-1",
  email: "a@example.com",
  display_name: "Reviewer",
  created_at: "2026-11-08T12:00:00Z",
};
const signedIn = {
  data: { user: { id: "user-1" }, session: { id: "session-1" } },
  error: null,
};
const signedOut = { data: null, error: null };
const wrapper = ({ children }: { children: React.ReactNode }) => (
  <AuthProvider>{children}</AuthProvider>
);
async function ready() {
  const { result } = renderHook(() => useAuth(), { wrapper });
  await waitFor(() => expect(result.current.isPending).toBe(false));
  return result;
}
beforeEach(() => {
  vi.resetAllMocks();
  localStorage.clear();
  auth.authClient = neon;
  auth.getMe.mockResolvedValue(user);
  neon.getSession.mockResolvedValue(signedIn);
});
it("has no account and asks no service when Neon Auth is not set", async () => {
  auth.authClient = null;
  const result = await ready();
  expect(result.current.user).toBeNull();
  expect(result.current.error).toBe("");
  expect(auth.getMe).not.toHaveBeenCalled();
  expect(router.replace).not.toHaveBeenCalled();
});
it("restores a Neon Auth account", async () => {
  const result = await ready();
  expect(result.current.user?.id).toBe("user-1");
  expect(auth.setNeonSignedIn).toHaveBeenCalledWith(true);
});
it("stays signed out after a sign-out the service has not confirmed", async () => {
  localStorage.setItem("legacylift-neon-signed-out", "1");
  const result = await ready();
  expect(result.current.user).toBeNull();
  expect(neon.getSession).not.toHaveBeenCalled();
});
it("signs in, signs up without claiming a session, and signs out", async () => {
  neon.getSession.mockResolvedValue(signedOut);
  neon.signIn.email.mockResolvedValue({ error: null });
  neon.signUp.email.mockResolvedValue({ error: null });
  const result = await ready();
  expect(result.current.user).toBeNull();
  await act(async () => {
    expect(
      await result.current.signUp("Reviewer", "a@example.com", "Password123"),
    ).toBe(false);
  });
  expect(result.current.user).toBeNull();
  await act(() => result.current.signIn("a@example.com", "Password123"));
  expect(result.current.user?.id).toBe("user-1");
  await act(() => result.current.signOut());
  expect(result.current.user).toBeNull();
  expect(router.replace).toHaveBeenCalledWith("/sign-in");
});
it("shows Neon's answer when the password is wrong", async () => {
  neon.getSession.mockResolvedValue(signedOut);
  // The Neon client throws on a refused sign-in.
  neon.signIn.email.mockRejectedValue(
    Object.assign(new Error("Invalid email or password"), { status: 401 }),
  );
  const result = await ready();
  await act(async () => {
    await expect(
      result.current.signIn("a@example.com", "WrongPassword1"),
    ).rejects.toThrow("Invalid email or password");
  });
  expect(result.current.error).toBe("Invalid email or password");
  expect(result.current.user).toBeNull();
  expect(auth.getMe).not.toHaveBeenCalled();
});
it("reports an unreachable identity service at sign-in", async () => {
  neon.getSession.mockResolvedValue(signedOut);
  neon.signIn.email.mockRejectedValue(new TypeError("Failed to fetch"));
  const result = await ready();
  await act(async () => {
    await expect(
      result.current.signIn("a@example.com", "Password123"),
    ).rejects.toThrow("Could not reach the identity service.");
  });
  expect(result.current.user).toBeNull();
});
it("keeps a valid session during outages and restores it on retry", async () => {
  auth.getMe.mockRejectedValueOnce(
    new ApiError("Cannot reach the backend.", 0),
  );
  const result = await ready();
  expect(auth.clearToken).not.toHaveBeenCalled();
  expect(result.current.sessionUnavailable).toBe(true);
  await act(async () => result.current.retrySession());
  await waitFor(() => expect(result.current.user?.id).toBe("user-1"));
  expect(result.current.sessionUnavailable).toBe(false);
});
it("does not restore a late account response after sign-out", async () => {
  let resolve!: (value: typeof user) => void;
  auth.getMe.mockReturnValueOnce(
    new Promise((r) => {
      resolve = r;
    }),
  );
  const { result } = renderHook(() => useAuth(), { wrapper });
  await waitFor(() => expect(auth.getMe).toHaveBeenCalledTimes(1));
  await act(() => result.current.signOut());
  await act(async () => {
    resolve(user);
  });
  expect(result.current.user).toBeNull();
});
it("synchronizes sign-out and sign-in from another browser tab", async () => {
  const result = await ready();
  expect(result.current.user?.id).toBe("user-1");
  localStorage.setItem("legacylift-neon-signed-out", "1");
  await act(async () => {
    window.dispatchEvent(
      new StorageEvent("storage", { key: "legacylift-neon-signed-out" }),
    );
  });
  await waitFor(() => expect(result.current.isPending).toBe(false));
  expect(result.current.user).toBeNull();
  expect(auth.clearToken).toHaveBeenCalled();
  localStorage.removeItem("legacylift-neon-signed-out");
  await act(async () => {
    window.dispatchEvent(
      new StorageEvent("storage", { key: "legacylift-neon-signed-out" }),
    );
  });
  await waitFor(() => expect(result.current.user?.id).toBe("user-1"));
});
