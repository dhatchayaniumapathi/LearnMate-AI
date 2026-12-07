import { expect, test } from '@playwright/test';
import fs from 'node:fs';
import path from 'node:path';

const SCREENSHOT_DIR = path.resolve(process.cwd(), 'test-results/e2e-screenshots');

function buildMinimalPdfBuffer(text: string): Buffer {
  const safeText = text.replace(/\\/g, '\\\\').replace(/\(/g, '\\(').replace(/\)/g, '\\)');
  const stream = Buffer.from(`BT /F1 12 Tf 72 720 Td (${safeText}) Tj ET`, 'latin1');
  const objs = [
    Buffer.from('1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n', 'latin1'),
    Buffer.from('2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n', 'latin1'),
    Buffer.from(
      '3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>\nendobj\n',
      'latin1',
    ),
    Buffer.from('4 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n', 'latin1'),
    Buffer.concat([
      Buffer.from(`5 0 obj\n<< /Length ${stream.length} >>\nstream\n`, 'latin1'),
      stream,
      Buffer.from('\nendstream\nendobj\n', 'latin1'),
    ]),
  ];

  const parts: Buffer[] = [Buffer.from('%PDF-1.4\n', 'latin1')];
  let offset = parts[0].length;
  const offsets: number[] = [];
  for (const obj of objs) {
    offsets.push(offset);
    parts.push(obj);
    offset += obj.length;
  }
  const xrefPos = offset;
  let xref = `xref\n0 ${objs.length + 1}\n0000000000 65535 f \n`;
  for (const off of offsets) {
    xref += `${String(off).padStart(10, '0')} 00000 n \n`;
  }
  xref += `trailer\n<< /Size ${objs.length + 1} /Root 1 0 R >>\nstartxref\n${xrefPos}\n%%EOF\n`;
  parts.push(Buffer.from(xref, 'latin1'));
  return Buffer.concat(parts);
}

test('LearnMate AI full-stack browser E2E QA workflow', async ({ page }) => {
  fs.mkdirSync(SCREENSHOT_DIR, { recursive: true });

  const pageErrors: string[] = [];
  const unexpectedConsoleErrors: string[] = [];
  const unexpectedHttpErrors: string[] = [];

  page.on('pageerror', (err) => {
    pageErrors.push(err.message);
  });

  page.on('console', (msg) => {
    if (msg.type() === 'error') {
      const text = msg.text();
      // Initial signed-out bootstrap refresh / optional missing profile & schedule return 401/404 cleanly
      if (
        text.includes('status of 401') ||
        text.includes('status of 404')
      ) {
        return;
      }
      unexpectedConsoleErrors.push(text);
    }
  });

  page.on('response', (res) => {
    const status = res.status();
    const url = res.url();
    if (status >= 500 || status === 422) {
      unexpectedHttpErrors.push(`${status} ${url}`);
    } else if (status === 404 && !url.includes('/learning-profile') && !url.includes('/study-planner/schedules/active')) {
      unexpectedHttpErrors.push(`${status} ${url}`);
    }
  });

  const uniqueEmail = `pw.e2e.${Date.now()}@example.com`;
  const studentName = 'Playwright Student';
  const password = 'PlaywrightPass123!';

  // 1. Load app unauthenticated + verify connectivity & storage security
  await page.goto('/');
  await expect(page.getByText(/API Online/)).toBeVisible();
  await expect(page.getByText('Not signed in')).toBeVisible();
  await expect(page.getByText('Sign in to load live study metrics')).toBeVisible();

  const storageCounts = await page.evaluate(() => ({
    local: window.localStorage.length,
    session: window.sessionStorage.length,
  }));
  expect(storageCounts).toEqual({ local: 0, session: 0 });
  await page.screenshot({ path: path.join(SCREENSHOT_DIR, '01-signed-out-dashboard.png') });

  // Verify protected modules block unauthenticated view
  await page.getByRole('button', { name: /AI Study Tutor/i }).click();
  await expect(page.getByText('Sign in to start an AI Study Tutor session')).toBeVisible();
  await page.getByRole('button', { name: /Dashboard/i }).click();

  // 2. Register and log in via AuthModal
  await page.getByRole('button', { name: 'Sign In' }).first().click();
  const dialog = page.getByRole('dialog');
  await expect(dialog).toBeVisible();
  await dialog.getByRole('button', { name: 'Create Account' }).click();
  await dialog.locator('#auth-name').fill(studentName);
  await dialog.locator('#auth-email').fill(uniqueEmail);
  await dialog.locator('#auth-password').fill(password);
  await dialog.locator('button[type="submit"]').click();

  await expect(dialog).toBeHidden();
  await expect(page.getByText(studentName)).toBeVisible();
  await expect(page.getByText('Current Study Streak')).toBeVisible();
  await page.screenshot({ path: path.join(SCREENSHOT_DIR, '02-authenticated-dashboard.png') });

  // Verify zero token leakage into storage & cookie restoration across reload
  const postLoginStorage = await page.evaluate(() => ({
    local: window.localStorage.length,
    session: window.sessionStorage.length,
  }));
  expect(postLoginStorage).toEqual({ local: 0, session: 0 });

  await page.reload();
  await expect(page.getByText(studentName)).toBeVisible();
  await expect(page.getByText('Current Study Streak')).toBeVisible();

  // 3. Navigate through every sidebar item + check mobile responsive drawer
  const navChecks: Array<{ button: RegExp; heading: string }> = [
    { button: /AI Study Tutor/i, heading: 'AI Study Tutor' },
    { button: /Document Hub & RAG/i, heading: 'Document Hub & RAG' },
    { button: /Notes & Summaries/i, heading: 'Notes & Summaries' },
    { button: /Quizzes & Mock Tests/i, heading: 'Quizzes & Mock Tests' },
    { button: /Flashcard Decks/i, heading: 'Flashcard Decks' },
    { button: /Smart Study Planner/i, heading: 'Smart Study Planner' },
    { button: /Performance Analytics/i, heading: 'Performance Analytics' },
    { button: /Dashboard/i, heading: 'Dashboard' },
  ];
  for (const nav of navChecks) {
    await page.locator('aside nav').getByRole('button', { name: nav.button }).click();
    await expect(page.locator('header h1')).toHaveText(nav.heading);
  }

  // Mobile responsive check (390x844)
  await page.setViewportSize({ width: 390, height: 844 });
  const hasHorizontalOverflow = await page.evaluate(
    () => document.documentElement.scrollWidth > window.innerWidth + 2,
  );
  expect(hasHorizontalOverflow).toBe(false);
  await page.getByRole('button', { name: 'Open navigation menu' }).click();
  await expect(page.locator('aside')).toBeVisible();
  await page.screenshot({ path: path.join(SCREENSHOT_DIR, '03-mobile-drawer.png') });
  await page.getByRole('button', { name: 'Close navigation menu' }).click();
  await page.setViewportSize({ width: 1440, height: 900 });

  // 4. Document upload, listing, indexing completion & semantic search
  await page.locator('aside nav').getByRole('button', { name: /Document Hub & RAG/i }).click();
  const pdfBuffer = buildMinimalPdfBuffer(
    'Raft consensus protocol splits consensus into leader election, log replication, and safety. ' +
      'Randomized election timeouts prevent split votes across follower servers during leader failover.',
  );
  await page.locator('input[aria-label="Choose study document file"]').setInputFiles({
    name: 'raft_e2e.pdf',
    mimeType: 'application/pdf',
    buffer: pdfBuffer,
  });

  await expect(page.getByText('raft_e2e.pdf').first()).toBeVisible();
  // Wait for background polling to reach Indexed
  await expect(page.locator('span', { hasText: 'Indexed' }).first()).toBeVisible({
    timeout: 45_000,
  });

  // Semantic Search inside Document Hub
  await page
    .locator('input[aria-label="Semantic search query"]')
    .fill('How does Raft prevent split votes?');
  await page.locator('form button[type="submit"]', { hasText: 'Search' }).click();
  await expect(page.getByText(/matching excerpt/i)).toBeVisible();
  await expect(page.getByText(/Randomized election timeouts/i).first()).toBeVisible();
  await page.screenshot({ path: path.join(SCREENSHOT_DIR, '04-documents-semantic-search.png') });

  // 5. AI Study Tutor session and messaging + citations
  await page.locator('aside nav').getByRole('button', { name: /AI Study Tutor/i }).click();
  await page
    .locator('textarea[aria-label="Tutor question input"]')
    .fill('Why does Raft randomize election timeouts?');
  await page.getByRole('button', { name: 'Send message to AI Study Tutor' }).click();
  await expect(page.getByText(/AI Study Tutor •/).first()).toBeVisible({ timeout: 45_000 });
  const citationBtn = page.getByRole('button', { name: /Source Citation/i }).first();
  if (await citationBtn.isVisible()) {
    await citationBtn.click();
    await expect(page.getByText('raft_e2e.pdf').first()).toBeVisible();
  }
  await page.screenshot({ path: path.join(SCREENSHOT_DIR, '05-ai-tutor-session.png') });

  // 6. Notes generation and reading
  await page.locator('aside nav').getByRole('button', { name: /Notes & Summaries/i }).click();
  await page.getByPlaceholder('e.g., Oxidative phosphorylation').fill('Raft Consensus');
  await page.getByRole('button', { name: 'Generate Notes' }).click();
  await expect(page.getByText(/Saved Notes \(1\)/)).toBeVisible({ timeout: 45_000 });
  await page.screenshot({ path: path.join(SCREENSHOT_DIR, '06-notes-generated.png') });

  // 7. Quiz generation, submission and graded results
  await page.locator('aside nav').getByRole('button', { name: /Quizzes & Mock Tests/i }).click();
  await page.locator('select[aria-label="Quiz question format"]').selectOption('true_false');
  await page.locator('select[aria-label="Standard quiz difficulty"]').selectOption('easy');
  await page.locator('input[aria-label="Number of questions"]').fill('2');
  await page.getByRole('button', { name: 'Generate Quiz' }).click();
  await expect(page.getByRole('button', { name: 'Submit Answers' })).toBeVisible({
    timeout: 45_000,
  });

  // Answer all 2 True/False questions and submit
  const trueButtons = page.getByRole('button', { name: 'True', exact: true });
  const tfCount = await trueButtons.count();
  for (let i = 0; i < tfCount; i += 1) {
    await trueButtons.nth(i).click();
  }
  await page.getByRole('button', { name: 'Submit Answers' }).click();
  await expect(page.getByText('Attempt Score')).toBeVisible({ timeout: 25_000 });
  await page.screenshot({ path: path.join(SCREENSHOT_DIR, '07-quiz-graded-results.png') });

  // 8. Flashcard generation, reveal and SM-2 review
  await page.locator('aside nav').getByRole('button', { name: /Flashcard Decks/i }).click();
  await page.locator('input[aria-label="Number of flashcards"]').fill('2');
  await page.getByRole('button', { name: 'Generate Flashcard Deck' }).click();
  await expect(page.getByRole('button', { name: 'Reveal Answer' })).toBeVisible({
    timeout: 45_000,
  });
  await page.getByRole('button', { name: 'Reveal Answer' }).click();
  await expect(page.getByText('Answer / Explanation')).toBeVisible();
  await page.getByRole('button', { name: /4.*Good/i }).click();
  await expect(page.getByText(/Last card scheduled/i)).toBeVisible({ timeout: 20_000 });
  await page.screenshot({ path: path.join(SCREENSHOT_DIR, '08-flashcards-sm2-review.png') });

  // 9. Study planner, task completion, recommendations & learning profile
  await page.locator('aside nav').getByRole('button', { name: /Smart Study Planner/i }).click();

  // Learning Profile create & persist across reload
  await page.getByRole('button', { name: /Learning Profile & Insights/i }).click();
  await expect(page.getByText('Create Student Learning Profile')).toBeVisible();
  await page.locator('input[aria-label="Daily study goal minutes"]').fill('45');
  await page
    .getByPlaceholder('e.g., Master Distributed Systems, Score 90% on Finals')
    .fill('Master Raft Consensus');
  await page.getByRole('button', { name: 'Create Profile' }).click();
  await expect(page.getByText('Learning profile created and saved.')).toBeVisible();

  // Reload and verify learning profile persisted from backend
  await page.reload();
  await expect(page.getByText(studentName)).toBeVisible();
  await page.locator('aside nav').getByRole('button', { name: /Smart Study Planner/i }).click();
  await page.getByRole('button', { name: /Learning Profile & Insights/i }).click();
  await expect(page.locator('input[aria-label="Daily study goal minutes"]')).toHaveValue('45');
  await expect(
    page.getByPlaceholder('e.g., Master Distributed Systems, Score 90% on Finals'),
  ).toHaveValue('Master Raft Consensus');
  await page.screenshot({ path: path.join(SCREENSHOT_DIR, '09-learning-profile.png') });

  // Switch back to schedule, add exam, generate schedule, complete a task
  await page.getByRole('button', { name: /Multi-Day Schedule & Exams/i }).click();
  await page.getByRole('button', { name: 'Add Exam' }).click();
  await page.locator('input[aria-label="Exam title"]').fill('Distributed Midterm');
  await page.locator('input[aria-label="Exam subject"]').fill('CS401');
  await page.getByRole('button', { name: 'Save Exam Target' }).click();
  await expect(page.getByText('Distributed Midterm', { exact: true })).toBeVisible();

  await page.getByRole('button', { name: 'Generate Study Schedule' }).click();
  const completeBtn = page.getByRole('button', { name: 'Complete', exact: true }).first();
  await expect(completeBtn).toBeVisible({ timeout: 25_000 });
  await completeBtn.click();
  await expect(page.locator('span', { hasText: 'Completed' }).first()).toBeVisible({
    timeout: 20_000,
  });
  await page.screenshot({ path: path.join(SCREENSHOT_DIR, '10-study-planner-schedule.png') });

  // Recommendations tab + Go to Module deep link
  await page.locator('main').getByRole('button', { name: /Recommendations/i }).click();
  await expect(page.getByText('Personalized Learning Recommendations')).toBeVisible();
  await page.screenshot({ path: path.join(SCREENSHOT_DIR, '11-recommendations.png') });

  // Performance Analytics check after live learning activity
  await page.locator('aside nav').getByRole('button', { name: /Performance Analytics/i }).click();
  await page.getByRole('button', { name: '7d', exact: true }).click();
  await expect(page.getByText(/Quiz/i).first()).toBeVisible();
  await page.screenshot({ path: path.join(SCREENSHOT_DIR, '12-performance-analytics.png') });

  // 10. Logout, verify protected state, and test explicit Sign-In (login flow)
  await page.getByRole('button', { name: 'Sign out' }).click();
  await expect(page.getByText('Not signed in')).toBeVisible();
  await expect(page.getByText(/Sign in to/i).first()).toBeVisible();

  await page.reload();
  await expect(page.getByText('Not signed in')).toBeVisible();

  // Sign back in with registered credentials (Login tab)
  await page.getByRole('button', { name: 'Sign In' }).first().click();
  const loginDialog = page.getByRole('dialog');
  await expect(loginDialog).toBeVisible();
  await loginDialog.locator('#auth-email').fill(uniqueEmail);
  await loginDialog.locator('#auth-password').fill(password);
  await loginDialog.locator('button[type="submit"]').click();
  await expect(loginDialog).toBeHidden();
  await expect(page.getByText(studentName)).toBeVisible();

  // Final sign out
  await page.getByRole('button', { name: 'Sign out' }).click();
  await expect(page.getByText('Not signed in')).toBeVisible();

  expect(pageErrors, `Uncaught page errors: ${pageErrors.join('; ')}`).toEqual([]);
  expect(
    unexpectedConsoleErrors,
    `Unexpected console errors: ${unexpectedConsoleErrors.join('; ')}`,
  ).toEqual([]);
  expect(
    unexpectedHttpErrors,
    `Unexpected HTTP errors: ${unexpectedHttpErrors.join('; ')}`,
  ).toEqual([]);
});
