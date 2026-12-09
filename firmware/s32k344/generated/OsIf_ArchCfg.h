/*
 * Studio integration settings: S32K344 CM7_0, non-AUTOSAR, RTD 7.0.1.
 * Version macros match RTD 7.0.1 OsIf_ArchCfg/Mcal expectations.
 */
#ifndef OSIF_ARCHCFG_H
#define OSIF_ARCHCFG_H

#ifdef __cplusplus
extern "C" {
#endif

#include "Std_Types.h"

#define OSIF_ARCHCFG_VENDOR_ID                    43
#define OSIF_ARCHCFG_AR_RELEASE_MAJOR_VERSION     4
#define OSIF_ARCHCFG_AR_RELEASE_MINOR_VERSION     9
#define OSIF_ARCHCFG_AR_RELEASE_REVISION_VERSION  0
#define OSIF_ARCHCFG_SW_MAJOR_VERSION             7
#define OSIF_ARCHCFG_SW_MINOR_VERSION             0
#define OSIF_ARCHCFG_SW_PATCH_VERSION             1

#define MCAL_ARM_MARCH      (16)
#define MCAL_ARM_AARCH32    (32)
#define MCAL_ARM_AARCH64    (64)
#define MCAL_ARM_RARCH      (52)

#define MCAL_PLATFORM_ARM  MCAL_ARM_MARCH

#ifdef __cplusplus
}
#endif

#endif /* OSIF_ARCHCFG_H */
