"""Country-specific identity providers, which assign insurance and identity data to people and
households. The Japanese provider is in clinosim/countries/jp/identity_provider.py.

Background: AD-54; Issue #3194.
"""

from clinosim.modules.identity.providers.us import USIdentityProvider

__all__ = ["USIdentityProvider"]
