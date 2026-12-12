import { expect, test } from "@playwright/test";

test("late joiner receives recent live captions", async ({ browser }) => {
  const lecturer = await browser.newContext();
  const lecturerPage = await lecturer.newPage();
  await lecturerPage.goto("/register");
  const suffix = `${Date.now()}-${Math.random().toString(16).slice(2)}`;
  await lecturerPage
    .getByLabel("Email address")
    .fill(`late-lecturer-${suffix}@example.com`);
  await lecturerPage
    .getByLabel(/Password/)
    .fill("ClassBridge Phase1 Password!");
  await lecturerPage.getByRole("button", { name: "Register" }).click();
  await lecturerPage.getByLabel("Course").fill("Biology");
  await lecturerPage.getByLabel("Topic").fill("Homeostasis");
  await lecturerPage.getByLabel("Duration in minutes").fill("45");
  await lecturerPage.getByRole("button", { name: "Create classroom" }).click();
  const code = await lecturerPage
    .getByText(/^[A-HJ-NP-Z2-9]{6}$/)
    .textContent();
  await lecturerPage.getByRole("button", { name: "Start session" }).click();
  await expect(
    lecturerPage.getByRole("button", { name: "End session" }),
  ).toBeVisible();
  await expect(
    lecturerPage
      .locator("[aria-label='Caption transcript']")
      .getByText(/Today we are looking at how a machine learning model/),
  ).toBeVisible({ timeout: 30_000 });

  const student = await browser.newContext();
  const studentPage = await student.newPage();
  await studentPage.goto(`/join?code=${code}`);
  await expect(studentPage.getByLabel("Six-character join code")).toHaveValue(
    code ?? "",
  );
  await studentPage.getByLabel("Name to display").fill("Late student");
  await studentPage.getByRole("button", { name: "Join classroom" }).click();
  await expect(
    studentPage.getByRole("heading", { name: "Live captions" }),
  ).toBeVisible({ timeout: 10_000 });
  await expect(
    studentPage
      .locator("[aria-label='Caption transcript']")
      .getByText(/Today we are looking at how a machine learning model/),
  ).toBeVisible({ timeout: 10_000 });
  const firstSeq = await studentPage
    .locator("[aria-label='Caption transcript'] p")
    .count();
  expect(firstSeq).toBeGreaterThan(0);

  await expect(
    studentPage.getByLabel("Connection status: Connected"),
  ).toBeVisible({ timeout: 30_000 });

  await lecturerPage.getByRole("button", { name: "End session" }).click();
  await expect(studentPage.getByText(/This session has ended/)).toBeVisible({
    timeout: 10_000,
  });
  await lecturer.close();
  await student.close();
});
