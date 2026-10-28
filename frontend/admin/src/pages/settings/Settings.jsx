import { PageHeader } from '../../components/ui'
import { useAuth } from '../../context/AuthContext'
import { API_URL } from '../../services/api'

export default function Settings() {
  const { user } = useAuth()
  return (
    <>
      <PageHeader title="Settings" />
      <div className="card form narrow">
        <h3>Account</h3>
        <dl className="details">
          <dt>Name</dt>
          <dd>{user.full_name || '–'}</dd>
          <dt>Email</dt>
          <dd>{user.email}</dd>
          <dt>Company</dt>
          <dd>{user.tenant_name}</dd>
          <dt>Role</dt>
          <dd>{user.role}</dd>
          <dt>API</dt>
          <dd>
            <a href={`${API_URL}/docs`} target="_blank" rel="noreferrer">
              {API_URL}/docs
            </a>
          </dd>
        </dl>
      </div>
    </>
  )
}
