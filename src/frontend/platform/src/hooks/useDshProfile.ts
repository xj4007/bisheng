import request from '@/controllers/request'
import { useEffect, useState } from 'react'

type DshProfileResponse = {
    department_name: string | null
    tenant_type?: 'personal' | 'standard'
    quota_unconfigured?: boolean
    models_unconfigured?: boolean
}

type DshProfile = {
    userId: number
    department_name: string | null
    tenant_type: 'personal' | 'standard'
    quota_unconfigured: boolean
    models_unconfigured: boolean
}

export function useDshProfile(userId: number | undefined, enabled: boolean) {
    const [profile, setProfile] = useState<DshProfile | null>(null)
    useEffect(() => {
        if (!enabled || !userId) return
        const controller = new AbortController()
        void request.get<unknown, DshProfileResponse>('/api/v1/dsh/me/profile', { signal: controller.signal }).then((data) => {
            if (!controller.signal.aborted) setProfile({
                userId,
                department_name: data.department_name,
                tenant_type: data.tenant_type === 'personal' ? 'personal' : 'standard',
                quota_unconfigured: data.quota_unconfigured === true,
                models_unconfigured: data.models_unconfigured === true,
            })
        }).catch(() => {
            if (!controller.signal.aborted) setProfile(null)
        })
        return () => controller.abort()
    }, [userId, enabled])
    return enabled && profile?.userId === userId ? profile : null
}
