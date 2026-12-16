import { useState } from 'react'
import { mutate } from './api'
import { DateText, Form, History, State } from './ui'
import {
  roleLabel,
  type Activity,
  type JoinStatus,
  type Member,
  type Organization,
} from './types'
import { useResource } from './useResource'

type JoinCode = { id: string; expires_at: string; revoked_at: string | null }
type IssuedCode = JoinCode & { code: string }
type JoinRequest = JoinStatus & { name: string; email: string }
type Save = (path: string, method: string, data?: object) => Promise<void>

function MemberControls({
  member,
  recruiterChoices,
  isManager,
  save,
}: {
  member: Member
  recruiterChoices: Member[]
  isManager: boolean
  save: Save
}) {
  const path = `/settings/staff/${member.id}`
  const label = member.name || member.email
  return (
    <div className="member-controls">
      <Form
        key={member.role}
        className="inline-form"
        success="Role saved."
        action={(data) =>
          save(path, 'PATCH', { role: data.get('role') || null })
        }
      >
        <label>
          Role for {label}
          <select name="role" defaultValue={member.role ?? ''}>
            <option value="">No role</option>
            {isManager && <option value="admin">Admin</option>}
            <option value="recruiter">Recruiter</option>
            <option value="viewer">Viewer</option>
          </select>
        </label>
        <button className="button">Save role</button>
      </Form>
      {member.role === 'viewer' && member.state === 'active' && (
        <Form
          className="viewer-scope"
          key={[...member.recruiter_ids].sort().join(',')}
          success="Recruiter access saved."
          action={(data) =>
            save(`${path}/recruiters`, 'PUT', {
              recruiter_ids: data.getAll('recruiter'),
            })
          }
        >
          <p>Recruiters visible to {label}</p>
          {recruiterChoices.map((recruiter) => (
            <label className="check" key={recruiter.id}>
              <input
                type="checkbox"
                name="recruiter"
                value={recruiter.id}
                defaultChecked={member.recruiter_ids.includes(recruiter.id)}
              />
              {recruiter.name || recruiter.email}
            </label>
          ))}
          <button className="button">Save recruiter access</button>
        </Form>
      )}
      <div className="actions">
        <Form
          action={() =>
            save(`${path}/state`, 'PATCH', {
              state: member.state === 'active' ? 'suspended' : 'active',
            })
          }
        >
          <button className="button">
            {member.state === 'active' ? 'Suspend' : 'Restore'}
          </button>
        </Form>
        <Form action={() => save(path, 'DELETE')}>
          <button className="button danger" aria-label={`Remove ${label}`}>
            Remove
          </button>
        </Form>
      </div>
    </div>
  )
}

export default function OrganizationSettings({
  organization,
  actor,
  token,
  refresh,
}: {
  organization: Organization
  actor: Member
  token: string
  refresh: () => void
}) {
  const admin = actor.role === 'admin'
  const manager = actor.id === organization.management_id
  const staff = useResource<Member[]>('/settings/staff', token)
  const codes = useResource<JoinCode[]>(
    admin ? '/settings/join-codes' : null,
    token,
  )
  const requests = useResource<JoinRequest[]>(
    admin ? '/settings/join-requests' : null,
    token,
  )
  const audit = useResource<Activity[]>(
    admin ? '/settings/activity' : null,
    token,
  )
  const [issued, setIssued] = useState<IssuedCode>()
  const recruiters = (staff.data ?? []).filter(
    (row) => row.role === 'recruiter' && row.state === 'active',
  )
  async function save(path: string, method: string, data?: object) {
    await mutate(path, method, data, token)
    staff.reload()
    codes.reload()
    requests.reload()
    audit.reload()
    refresh()
  }
  return (
    <>
      <section className="panel">
        <h2>Organization</h2>
        {admin ? (
          <Form
            action={(data) =>
              save('/settings/organization', 'PATCH', Object.fromEntries(data))
            }
            success="Organization saved."
          >
            <label>
              Organization name
              <input
                name="name"
                defaultValue={organization.name}
                maxLength={160}
                required
              />
            </label>
            <button className="button primary">Save organization</button>
          </Form>
        ) : (
          <p>{organization.name}</p>
        )}
      </section>
      {admin && (
        <div className="two-column">
          <section className="panel">
            <h2>Join codes</h2>
            <p>
              Share a code with someone you want to invite. Codes expire after
              24 hours.
            </p>
            <Form
              action={async () => {
                const response = await mutate(
                  '/settings/join-codes',
                  'POST',
                  undefined,
                  token,
                )
                setIssued((await response.json()) as IssuedCode)
                codes.reload()
                audit.reload()
              }}
            >
              <button className="button primary">Generate join code</button>
            </Form>
            {issued && (
              <label>
                New join code
                <input
                  value={issued.code}
                  readOnly
                  onFocus={(event) => event.currentTarget.select()}
                />
              </label>
            )}
            <State {...codes} />
            <ul className="records">
              {codes.data
                ?.filter((code) => !code.revoked_at)
                .map((code) => (
                  <li key={code.id}>
                    <span>
                      Expires <DateText value={code.expires_at} />
                    </span>
                    <Form
                      action={async () => {
                        await save(`/settings/join-codes/${code.id}`, 'DELETE')
                        if (issued?.id === code.id) setIssued(undefined)
                      }}
                    >
                      <button className="button">Revoke code</button>
                    </Form>
                  </li>
                ))}
            </ul>
          </section>
          <section className="panel">
            <h2>Join requests</h2>
            <button className="button" onClick={requests.reload}>
              Refresh requests
            </button>
            <State
              {...requests}
              empty={
                requests.data?.length === 0 ? 'No pending requests.' : undefined
              }
            />
            <ul className="records">
              {requests.data?.map((request) => (
                <li key={request.id}>
                  <div>
                    <strong>{request.name}</strong>
                    <p className="muted">{request.email}</p>
                  </div>
                  <div className="actions">
                    <Form
                      action={() =>
                        save(
                          `/settings/join-requests/${request.id}/approved`,
                          'POST',
                        )
                      }
                    >
                      <button
                        className="button primary"
                        aria-label={`Approve ${request.name}`}
                      >
                        Approve
                      </button>
                    </Form>
                    <Form
                      action={() =>
                        save(
                          `/settings/join-requests/${request.id}/declined`,
                          'POST',
                        )
                      }
                    >
                      <button
                        className="button"
                        aria-label={`Decline ${request.name}`}
                      >
                        Decline
                      </button>
                    </Form>
                  </div>
                </li>
              ))}
            </ul>
          </section>
        </div>
      )}
      <section className="panel">
        <h2>Members</h2>
        <State {...staff} />
        <ul className="records">
          {staff.data?.map((member) => (
            <li key={member.id}>
              <div>
                <strong>{member.name || member.email}</strong>
                {member.name && <p className="muted">{member.email}</p>}
                <p className="muted">
                  {member.id === organization.management_id
                    ? 'Management account · '
                    : ''}
                  {roleLabel(member.role)}
                  {member.state === 'suspended' ? ' · Suspended' : ''}
                </p>
              </div>
              {admin &&
                member.id !== organization.management_id &&
                (manager || member.role !== 'admin') && (
                  <MemberControls
                    member={member}
                    recruiterChoices={recruiters}
                    isManager={manager}
                    save={save}
                  />
                )}
            </li>
          ))}
        </ul>
      </section>
      {admin && (
        <section className="panel">
          <h2>Staff activity</h2>
          <State {...audit} />
          {audit.data && <History events={audit.data} />}
        </section>
      )}
    </>
  )
}
