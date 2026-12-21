export class ApiError extends Error {
  constructor(message, status) {
    super(message)

    this.name = 'ApiError'
    this.status = status
  }
}


function getErrorMessage(data, status) {
  const detail = data?.detail

  if (typeof detail === 'string') {
    return detail
  }

  if (typeof detail?.message === 'string') {
    return detail.message
  }

  if (Array.isArray(detail)) {
    return detail
      .map((item) => {
        const field = item.loc?.slice(1).join('.') || 'Request'

        return `${field}: ${item.msg}`
      })
      .join('; ')
  }

  return `Request failed with HTTP ${status}.`
}


export async function apiRequest(
  path,
  {
    method = 'GET',
    token,
    body,
    signal,
  } = {}
) {
  const headers = {
    Accept: 'application/json',
  }

  if (body !== undefined) {
    headers['Content-Type'] = 'application/json'
  }

  if (token) {
    headers.Authorization = `Bearer ${token}`
  }

  let response

  try {
    response = await fetch(path, {
      method,
      headers,
      body: body !== undefined
        ? JSON.stringify(body)
        : undefined,
      signal,
      cache: 'no-store',
    })
  } catch (error) {
    if (error.name === 'AbortError') {
      throw error
    }

    throw new ApiError(
      'Unable to connect to Twiggy Genie. Check whether the backend is running.',
      0
    )
  }

  const text = await response.text()

  let data = null

  if (text) {
    try {
      data = JSON.parse(text)
    } catch {
      throw new ApiError(
        'The backend returned an invalid response.',
        response.status
      )
    }
  }

  if (!response.ok) {
    throw new ApiError(
      getErrorMessage(data, response.status),
      response.status
    )
  }

  return data
}


export function extractToken(data) {
  const token = data?.token ?? data?.access_token

  if (typeof token !== 'string' || !token.trim()) {
    throw new Error(
      'Authentication succeeded but no supported token field was returned.'
    )
  }

  return token
}


export const authApi = {
  signup(payload) {
    return apiRequest('/api/auth/signup', {
      method: 'POST',
      body: payload,
    })
  },

  login(payload) {
    return apiRequest('/api/auth/login', {
      method: 'POST',
      body: payload,
    })
  },

  createDemo(payload) {
    return apiRequest('/api/eval/token', {
      method: 'POST',
      body: payload,
    })
  },
}


export const profileApi = {
  get(token, signal) {
    return apiRequest('/api/profile', {
      token,
      signal,
    })
  },

  update(token, payload) {
    return apiRequest('/api/profile', {
      method: 'PATCH',
      token,
      body: payload,
    })
  },
}