import { mutate } from './api'
import { Form, Heading, History, State } from './ui'
import type { Activity, Me, Member } from './types'
import { useResource } from './useResource'

export default function SettingsPage({
  me,
  token,
  refresh,
}: {
  me: Me
  token: string
  refresh: () => void
}) {
  const admin = me.member.role === 'admin'
  const staff = useResource<Member[]>(admin ? '/settings/staff' : null, token)
  const audit = useResource<Activity[]>(
    admin ? '/settings/activity' : null,
    token,
  )
  async function save(path: string, method: string, data?: object) {
    await mutate(path, method, data, token)
    staff.reload()
    audit.reload()
    refresh()
  }
  return (
    <>
      <Heading
        title="Settings"
        description="Manage your account and recruitment workspace."
      />
      <section className="panel">
        <h2>Account</h2>
        <dl className="account">
          <div>
            <dt>Email</dt>
            <dd>{me.member.email}</dd>
          </div>
          <div>
            <dt>Role</dt>
            <dd>{admin ? 'Organization admin' : 'Recruiter'}</dd>
          </div>
          <div>
            <dt>Organization</dt>
            <dd>{me.organization.name}</dd>
          </div>
        </dl>
      </section>
      {admin && (
        <>
          <div className="two-column">
            <section className="panel">
              <h2>Organization</h2>
              <Form
                action={(data) =>
                  save(
                    '/settings/organization',
                    'PATCH',
                    Object.fromEntries(data),
                  )
                }
                success="Organization saved."
              >
                <label>
                  Organization name
                  <input
                    defaultValue={me.organization.name}
                    name="name"
                    required
                    maxLength={160}
                  />
                </label>
                <button className="button primary">Save organization</button>
              </Form>
            </section>
            <section className="panel">
              <h2>Invite staff</h2>
              <Form
                action={(data) =>
                  save('/settings/staff', 'POST', Object.fromEntries(data))
                }
                success="Invitation recorded."
              >
                <label>
                  Email address
                  <input type="email" name="email" required />
                </label>
                <label>
                  Role
                  <select name="role">
                    <option value="recruiter">Recruiter</option>
                    <option value="admin">Organization admin</option>
                  </select>
                </label>
                <button className="button primary">Send invitation</button>
              </Form>
            </section>
          </div>
          <section className="panel">
            <h2>Staff</h2>
            <State {...staff} />
            <ul className="records">
              {staff.data?.map((member) => (
                <li key={member.id}>
                  <div>
                    <strong>{member.email}</strong>
                    <p className="muted">{member.state}</p>
                  </div>
                  {member.state !== 'revoked' && (
                    <div className="actions">
                      <Form
                        key={member.role}
                        action={(data) =>
                          save(
                            `/settings/staff/${member.id}`,
                            'PATCH',
                            Object.fromEntries(data),
                          )
                        }
                        success="Role saved."
                        className="inline-form"
                      >
                        <label className="sr-only" htmlFor={member.id}>
                          Role for {member.email}
                        </label>
                        <select
                          id={member.id}
                          name="role"
                          defaultValue={member.role}
                        >
                          <option value="admin">Organization admin</option>
                          <option value="recruiter">Recruiter</option>
                        </select>
                        <button className="button">Save role</button>
                      </Form>
                      <Form
                        action={() =>
                          save(`/settings/staff/${member.id}`, 'DELETE')
                        }
                      >
                        <button
                          className="button danger"
                          aria-label={`Revoke access for ${member.email}`}
                        >
                          Revoke access
                        </button>
                      </Form>
                    </div>
                  )}
                </li>
              ))}
            </ul>
          </section>
          <section className="panel">
            <h2>Staff activity</h2>
            <State {...audit} />
            {audit.data && <History events={audit.data} />}
          </section>
        </>
      )}
    </>
  )
}
