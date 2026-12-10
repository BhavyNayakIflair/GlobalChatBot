export const DEFAULT_LOCALE = 'en'

export const ADMIN_STRINGS = {
  en: {
    appName: 'Global Chatbot',
    nav: {
      dashboard: 'Dashboard',
      chatbots: 'Chatbots',
      conversations: 'Conversations',
      leads: 'Leads',
      settings: 'Settings',
      signOut: 'Sign out',
    },
    auth: {
      welcomeBack: 'Welcome back',
      createWorkspace: 'Create your workspace',
      signIn: 'Sign in',
      createAccount: 'Create account',
      pleaseWait: 'Please wait…',
      forgotPassword: 'Forgot password?',
      inviteOnlyNotice: 'Registration is invite-only. Ask your workspace owner for an invite link.',
      closedNotice: 'Self-registration is closed on this workspace.',
    },
    settings: {
      title: 'Settings',
      subtitle: 'Workspace account, team roles, and security controls.',
      tabs: {
        profile: 'Profile',
        workspace: 'Workspace',
        team: 'Team',
        security: 'Security',
        billing: 'Billing',
        audit: 'Audit log',
      },
      billing: {
        planAndUsage: 'Plan & Usage',
        upgradePro: 'Upgrade to Pro',
        upgradeBusiness: 'Upgrade to Business',
        manageSubscription: 'Manage subscription',
        loading: 'Loading billing…',
      },
    },
  },
}

export function getAdminStrings(locale = DEFAULT_LOCALE) {
  const normalized = String(locale || DEFAULT_LOCALE).trim().toLowerCase().split('-')[0]
  return ADMIN_STRINGS[normalized] || ADMIN_STRINGS[DEFAULT_LOCALE]
}
