export const DEFAULT_LOCALE = 'en'

export const WIDGET_STRINGS = {
  en: {
    chatTitleFallback: 'Chat',
    statusOffline: 'Offline',
    statusHumanConnected: 'Connected with a team member',
    statusInstant: 'Typically replies instantly',
    newConversationTitle: 'Start a new conversation',
    newConversationLabel: 'New conversation',
    closeChatLabel: 'Close chat',
    openChatLabel: 'Open chat',
    poweredBy: 'Powered by Global Chatbot',
    messagePlaceholder: 'Type your message…',
    messageAriaLabel: 'Message',
    sendMessageLabel: 'Send message',
    copyMessageLabel: 'Copy message',
    copyMessageTitle: 'Copy',
    helpfulLabel: 'Helpful',
    notHelpfulLabel: 'Not helpful',
    sourceCitationLabel: 'Source citation',
    workingOnIt: 'Working on it…',
    toolLabels: {
      capture_lead: 'Saving your details…',
      book_appointment: 'Checking calendar…',
      handoff_to_human: 'Notifying the team…',
    },
    limitQuotaExceeded: "We've temporarily reached our chat capacity. Please try again in a little while or leave your contact details.",
    limitRateLimited: "You're sending messages a bit too quickly. Please wait a few seconds and try again.",
    genericError: 'Sorry, something went wrong. Please try again.',
  },
}

export function getWidgetStrings(locale) {
  const normalized = String(locale || DEFAULT_LOCALE).trim().toLowerCase().split('-')[0]
  return WIDGET_STRINGS[normalized] || WIDGET_STRINGS[DEFAULT_LOCALE]
}
