# Pinned Rust daed v3.2.4
include $(TOPDIR)/rules.mk

PKG_NAME:=daed
PKG_VERSION:=3.2.4
PKG_RELEASE:=1
PKG_LICENSE:=AGPL-3.0-only
PKG_MAINTAINER:=Quan-0505

include $(INCLUDE_DIR)/package.mk

# Preserve the exact, verified upstream Rust release binary.
RSTRIP:=:

define Package/daed
  SECTION:=net
  CATEGORY:=Network
  TITLE:=daed Rust DAED network console
  URL:=https://github.com/Quan-0505/rust-daed
  DEPENDS:=+tc +ip-full
endef

define Package/daed/description
  Rust native daed with DaeNext data plane and local Web console.
endef

define Package/daed/conffiles
/etc/config/daed
endef

define Package/daed/install
	$(INSTALL_DIR) $(1)
	$(CP) $(CURDIR)/prebuilt-data/. $(1)/
	$(CP) $(CURDIR)/files/. $(1)/
	chmod 0755 $(1)/usr/bin/daed $(1)/etc/init.d/daed $(1)/etc/uci-defaults/99-daed-rust-enable
endef

define Build/Prepare
endef
define Build/Configure
endef
define Build/Compile
endef

$(eval $(call BuildPackage,daed))
