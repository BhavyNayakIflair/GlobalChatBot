/**
 * End-to-end smoke test using Playwright against a running API + Admin instance.
 * Flow: login -> create chatbot -> add knowledge -> chat via widget -> capture lead -> test webhook integration.
 *
 * Env:
 *   E2E_ADMIN_URL (default http://localhost:5173)
 *   E2E_API_URL   (default http://localhost:8000)
 *   E2E_EMAIL     (default admin@demo.com)
 *   E2E_PASSWORD  (default admin12345)
 */
import assert from 'node:assert/strict'
import { chromium } from 'playwright'

const ADMIN_URL = (process.env.E2E_ADMIN_URL || 'http://localhost:5173').replace(/\/$/, '')
const API_URL = (process.env.E2E_API_URL || 'http://localhost:8000').replace(/\/$/, '')
const EMAIL = process.env.E2E_EMAIL || 'admin@demo.com'
const PASSWORD = process.env.E2E_PASSWORD || 'admin12345'

async function main() {
  const browser = await chromium.launch()
  const context = await browser.newContext()
  const page = await context.newPage()

  try {
    // 1. Login
    await page.goto(`${ADMIN_URL}/login`)
    await page.fill('input[type="email"]', EMAIL)
    await page.fill('input[type="password"]', PASSWORD)
    await page.click('button:has-text("Sign in")')
    await page.waitForURL(`${ADMIN_URL}/`, { timeout: 15000 })

    // 2. Create chatbot (3-step wizard)
    await page.goto(`${ADMIN_URL}/chatbots/new`)
    await page.fill('input[required]', 'Playwright Smoke Bot')
    await page.click('button:has-text("Continue")')
    await page.click('button:has-text("Continue")')
    await page.click('button:has-text("Create chatbot")')
    await page.waitForURL(/\/chatbots\/[^/]+\?tab=knowledge/, { timeout: 15000 })
    const botUrl = page.url()
    const botId = botUrl.match(/\/chatbots\/([^/?]+)/)?.[1]
    assert.ok(botId, 'Expected chatbot ID in URL')

    // 3. Add knowledge text
    await page.click('button:has-text("Text")')
    await page.fill('input[required]', 'Hours')
    await page.fill('textarea[required]', 'Our office hours are Monday to Friday 9am to 6pm.')
    await page.click('button:has-text("Add to knowledge")')
    await page.waitForSelector('text=Hours', { timeout: 20000 })

    // 4. Add webhook integration and run Send test
    await page.goto(`${ADMIN_URL}/chatbots/${botId}?tab=integrations`)
    await page.click('text=CRM / Webhook >> .. >> button:has-text("Add integration")')
    await page.fill('input[required]', 'https://127.0.0.1:59999/webhook')
    await page.click('button:has-text("Save")')
    await page.waitForSelector('button:has-text("Send test")', { timeout: 10000 })
    await page.click('button:has-text("Send test")')
    await page.waitForSelector('[role="status"]', { timeout: 10000 })

    // 5. Open demo page and chat via Shadow DOM widget
    await page.click('button:has-text("Install & test")')
    const demoLink = page.locator('a:has-text("Open test page")[href^="http"]')
    await demoLink.waitFor({ timeout: 15000 })
    const demoHref = await demoLink.getAttribute('href')
    assert.ok(demoHref, 'Expected demo link')

    const widgetPage = await context.newPage()
    await widgetPage.goto(demoHref.startsWith('http') ? demoHref : `${API_URL}${demoHref}`)
    // The host element is a zero-size wrapper (children are position:fixed inside Shadow DOM),
    // so wait for the visible launcher inside the shadow root instead. Playwright pierces open shadow roots.
    await widgetPage.waitForSelector('#global-chatbot-widget .gcb-launcher', { state: 'visible', timeout: 10000 })

    // Open widget launcher inside Shadow DOM and ask a question
    await widgetPage.evaluate(() => {
      window.GlobalChatbot?.open()
    })
    const input = widgetPage.locator('#global-chatbot-widget').locator('textarea')
    await input.fill('What are your office hours?')
    await input.press('Enter')
    await widgetPage.locator('#global-chatbot-widget').locator('text=Monday to Friday').waitFor({ timeout: 15000 })

    console.log('Playwright e2e smoke test passed.')
  } finally {
    await browser.close()
  }
}

main().catch((err) => {
  console.error(err)
  process.exit(1)
})
