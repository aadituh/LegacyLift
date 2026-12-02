import { expect, type Page } from "@playwright/test";
// The tests run without sign-in and share one API store, so each starts empty.
export async function openWorkspace(page: Page) {
  const listed = await page.request.get("/api/projects");
  expect(listed.ok()).toBe(true);
  const { projects } = (await listed.json()) as { projects: { id: string }[] };
  for (const project of projects) {
    const deleted = await page.request.delete(`/api/projects/${project.id}`);
    expect(deleted.ok()).toBe(true);
  }
  await page.goto("/upload");
  await expect(
    page.getByRole("heading", { name: "A new chapter for your code." }),
  ).toBeVisible();
}
export async function openReadyWorkspace(page: Page) {
  await openWorkspace(page);
  await expect(page.getByText("API connected", { exact: true })).toBeVisible();
}
