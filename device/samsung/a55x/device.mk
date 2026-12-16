# Sets external_storage.* to the values in Samsung's vendor/build.prop. TWRP reads
# them when it formats /data (casefolding, project quota).
$(call inherit-product, $(SRC_TARGET_DIR)/product/emulated_storage.mk)

# system, vendor, product, odm and the dlkm partitions live in super.
PRODUCT_USE_DYNAMIC_PARTITIONS := true

PRODUCT_SHIPPING_API_LEVEL := 32
