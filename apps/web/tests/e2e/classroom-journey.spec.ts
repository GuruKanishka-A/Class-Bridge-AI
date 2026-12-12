import { expect, test } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

test("lecturer creates a classroom and a second browser context joins", async ({
  browser,
}) => {
  const lecturer = await browser.newContext();
  const lecturerPage = await lecturer.newPage();
  await lecturerPage.goto("/register");
  const suffix = `${Date.now()}-${Math.random().toString(16).slice(2)}`;
  await lecturerPage
    .getByLabel("Email address")
    .fill(`lecturer-${suffix}@example.com`);
  await lecturerPage
    .getByLabel(/Password/)
    .fill("ClassBridge Phase0 Password!");
  await lecturerPage.getByRole("button", { name: "Register" }).click();
  await expect(lecturerPage).toHaveURL(/lecturer\/classrooms\/new/);
  await lecturerPage.getByLabel("Course").fill("Accessibility 101");
  await lecturerPage.getByLabel("Topic").fill("Inclusive teaching");
  await lecturerPage.getByLabel("Duration in minutes").fill("50");
  await lecturerPage.getByRole("button", { name: "Create classroom" }).click();
  await expect(
    lecturerPage.getByRole("heading", { name: "Classroom ready" }),
  ).toBeVisible();
  const codeLabel = await lecturerPage
    .getByText(/^[A-HJ-NP-Z2-9]{6}$/)
    .textContent();
  expect(codeLabel).toMatch(/^[A-HJ-NP-Z2-9]{6}$/);

  const student = await browser.newContext();
  const studentPage = await student.newPage();
  await studentPage.goto("/join");
  await studentPage.getByLabel("Six-character join code").fill(codeLabel ?? "");
  await studentPage.getByLabel("Name to display").fill("Taylor");
  await studentPage.getByRole("button", { name: "Join classroom" }).click();
  await expect(studentPage).toHaveURL(/waiting/);
  const waitingRoomUrl = studentPage.url();
  await expect(
    studentPage.getByRole("heading", { name: "Your classroom" }),
  ).toBeVisible();
  await expect(
    studentPage.getByText(
      "You’re connected. Please wait for your lecturer to begin.",
    ),
  ).toBeVisible();
  const participantToken = await studentPage.evaluate(() =>
    sessionStorage.getItem("classbridge:participant-token"),
  );
  expect(participantToken).toBeTruthy();

  await lecturerPage.getByRole("button", { name: "Start session" }).click();
  await expect(
    lecturerPage.getByRole("button", { name: "End session" }),
  ).toBeVisible();
  await expect(
    studentPage.getByRole("heading", { name: "Live captions" }),
  ).toBeVisible({ timeout: 10_000 });
  await expect(studentPage).toHaveURL(waitingRoomUrl);
  await expect(
    studentPage.getByText(
      /Today we are looking at how a machine learning model/,
    ),
  ).toBeVisible({ timeout: 30_000 });
  const transcript = studentPage.locator("[aria-label='Caption transcript']");
  const firstFinal = transcript.locator("p").filter({
    hasText:
      /^Today we are looking at how a machine learning model learns from examples\.$/,
  });
  await expect(firstFinal).toBeVisible();
  const lockedFinalText = await firstFinal.textContent();
  await expect(firstFinal).not.toHaveClass(/opacity-70/);
  const interim = studentPage.getByLabel("Interim caption");
  await expect(interim).toBeVisible();
  await expect(interim).toHaveClass(/opacity-70/);
  await expect(
    transcript.getByText(
      /^A training dataset contains input features and target labels\.$/,
    ),
  ).toBeVisible({ timeout: 10_000 });
  await expect(firstFinal).toHaveText(lockedFinalText ?? "");

  const accessibility = await new AxeBuilder({ page: studentPage })
    .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"])
    .analyze();
  expect(accessibility.violations).toEqual([]);
  await expect(
    studentPage.getByRole("button", { name: "Pause and scroll back" }),
  ).toBeVisible();
  await studentPage.getByRole("link", { name: /Home/ }).focus();
  await studentPage.keyboard.press("Tab");
  await studentPage.keyboard.press("ArrowDown");
  await expect(studentPage.getByLabel("Caption size")).toHaveValue("text-3xl");
  await studentPage.keyboard.press("Tab");
  await studentPage.keyboard.press("ArrowDown");
  await expect(studentPage.getByLabel("Caption theme")).toHaveValue("dark");
  await studentPage.keyboard.press("Tab");
  await studentPage.keyboard.press("ArrowDown");
  await expect(studentPage.getByLabel("Visible caption lines")).toHaveValue(
    "5",
  );
  await studentPage.keyboard.press("Tab");
  const pauseButton = studentPage.getByRole("button", {
    name: "Pause and scroll back",
  });
  await expect(pauseButton).toBeFocused();
  await studentPage.keyboard.press("Enter");
  await studentPage.keyboard.press("Tab");
  const jumpButton = studentPage.getByRole("button", { name: "Jump to live" });
  await expect(jumpButton).toBeFocused();
  await studentPage.keyboard.press("Enter");
  await expect(jumpButton).not.toBeVisible();

  await lecturer.close();
  await student.close();
});
