from typing import Dict

CREDENTIALS_PATTERNS: Dict[str, str] = {
    # 1. Bearer Token HTTP Authorization
    "BEARER_TOKEN": r"(?i)\bBearer\s+[a-zA-Z0-9_\-\.]{24,}\b",

    # 2. JSON Web Token (JWT) Format: header.payload.signature
    "JWT_TOKEN": r"\beyJ[a-zA-Z0-9_\-]{10,}\.eyJ[a-zA-Z0-9_\-]{10,}\.[a-zA-Z0-9_\-]{10,}\b",

    # 3. OpenAI / Anthropic / HuggingFace API Keys
    "AI_API_KEYS": r"\b(?:sk-[a-zA-Z0-9_\-]{20,}|sk-ant-[a-zA-Z0-9_\-]{20,}|hf_[a-zA-Z0-9]{30,})\b",

    # 4. GitHub Personal Access Token (classic & fine-grained)
    "GITHUB_TOKEN": r"\b(?:ghp_[a-zA-Z0-9]{36}|github_pat_[a-zA-Z0-9]{22}_[a-zA-Z0-9]{59})\b",

    # 5. AWS Access Key ID
    "AWS_ACCESS_KEY": r"\b(?:AKIA|ABIA|ACCA|ASIA)[0-9A-Z]{16}\b",

    # 6. RSA / OpenSSH Private Keys
    "PRIVATE_KEY": r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----[\s\S]*?-----END (?:RSA |EC |OPENSSH )?PRIVATE KEY-----",

    # 7. Kata Sandi Labeled (Password / Kata sandi / PIN)
    "PASSWORD_LABELED": r"(?i)\b(?:password|kata\s*sandi|pin\s*atm|secret)\s*[:=]\s*([^\s]{4,})\b",
}
