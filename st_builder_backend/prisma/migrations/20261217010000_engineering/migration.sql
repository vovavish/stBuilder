-- CreateEnum
CREATE TYPE "RevisionStatus" AS ENUM ('READY', 'REJECTED', 'PUBLISHED', 'WITHDRAWN');

-- CreateTable
CREATE TABLE "Workspace" (
    "id" SERIAL NOT NULL,
    "ownerId" INTEGER NOT NULL,

    CONSTRAINT "Workspace_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "SiteCatalog" (
    "siteId" INTEGER NOT NULL,
    "workspaceId" INTEGER NOT NULL,

    CONSTRAINT "SiteCatalog_pkey" PRIMARY KEY ("siteId")
);

-- CreateTable
CREATE TABLE "EngineeringSource" (
    "id" SERIAL NOT NULL,
    "siteId" INTEGER NOT NULL,
    "kind" TEXT NOT NULL,
    "externalSpace" TEXT NOT NULL,
    "credentialRef" TEXT NOT NULL,
    "mode" TEXT NOT NULL DEFAULT 'MANUAL',
    "nextCheck" TIMESTAMP(3),
    "lastCheck" TIMESTAMP(3),
    "selection" TEXT[],

    CONSTRAINT "EngineeringSource_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "ExternalBinding" (
    "id" SERIAL NOT NULL,
    "sourceId" INTEGER NOT NULL,
    "externalKey" TEXT NOT NULL,
    "productId" INTEGER NOT NULL,

    CONSTRAINT "ExternalBinding_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "Product" (
    "id" SERIAL NOT NULL,
    "siteId" INTEGER NOT NULL,
    "code" TEXT NOT NULL,

    CONSTRAINT "Product_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "MappingProfile" (
    "id" SERIAL NOT NULL,
    "sourceId" INTEGER NOT NULL,
    "version" INTEGER NOT NULL,
    "rules" JSONB NOT NULL,

    CONSTRAINT "MappingProfile_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "ReleaseSnapshot" (
    "id" SERIAL NOT NULL,
    "profileId" INTEGER NOT NULL,
    "externalKey" TEXT NOT NULL,
    "release" TEXT NOT NULL,
    "iteration" INTEGER NOT NULL,
    "sourceName" TEXT NOT NULL,
    "fingerprint" TEXT NOT NULL,
    "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT "ReleaseSnapshot_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "AttributeValue" (
    "id" SERIAL NOT NULL,
    "snapshotId" INTEGER NOT NULL,
    "field" TEXT NOT NULL,
    "rawValue" TEXT NOT NULL,
    "rawUnit" TEXT NOT NULL,
    "name" TEXT NOT NULL,
    "value" TEXT NOT NULL,
    "unit" TEXT NOT NULL,
    "factor" TEXT NOT NULL,

    CONSTRAINT "AttributeValue_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "AssetVersion" (
    "id" SERIAL NOT NULL,
    "snapshotId" INTEGER NOT NULL,
    "role" TEXT NOT NULL,
    "name" TEXT NOT NULL,
    "origin" TEXT NOT NULL,
    "bytes" INTEGER NOT NULL,
    "sha256" TEXT NOT NULL,

    CONSTRAINT "AssetVersion_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "DerivedAsset" (
    "id" SERIAL NOT NULL,
    "assetId" INTEGER NOT NULL,
    "inputHash" TEXT NOT NULL,
    "profile" TEXT NOT NULL,
    "sha256" TEXT NOT NULL,
    "bytes" INTEGER NOT NULL,
    "metrics" JSONB NOT NULL,

    CONSTRAINT "DerivedAsset_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "ProductRevision" (
    "id" SERIAL NOT NULL,
    "productId" INTEGER NOT NULL,
    "snapshotId" INTEGER NOT NULL,
    "composition" TEXT NOT NULL,
    "state" "RevisionStatus" NOT NULL DEFAULT 'READY',
    "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT "ProductRevision_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "RevisionFile" (
    "revisionId" INTEGER NOT NULL,
    "assetId" INTEGER NOT NULL,
    "role" TEXT NOT NULL,

    CONSTRAINT "RevisionFile_pkey" PRIMARY KEY ("revisionId","role")
);

-- CreateTable
CREATE TABLE "Publication" (
    "id" SERIAL NOT NULL,
    "siteId" INTEGER NOT NULL,
    "productId" INTEGER NOT NULL,
    "revisionId" INTEGER NOT NULL,
    "approvedBy" INTEGER NOT NULL,
    "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "supersededAt" TIMESTAMP(3),
    "manifest" JSONB NOT NULL,

    CONSTRAINT "Publication_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "IntegrationEvent" (
    "id" SERIAL NOT NULL,
    "sourceId" INTEGER NOT NULL,
    "eventKey" TEXT NOT NULL,
    "receivedAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT "IntegrationEvent_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "IntegrationRun" (
    "id" SERIAL NOT NULL,
    "sourceId" INTEGER NOT NULL,
    "eventId" INTEGER,
    "mode" TEXT NOT NULL,
    "request" JSONB NOT NULL,
    "state" TEXT NOT NULL DEFAULT 'QUEUED',
    "stage" TEXT NOT NULL DEFAULT 'QUEUE',
    "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "startedAt" TIMESTAMP(3),
    "finishedAt" TIMESTAMP(3),
    "leaseUntil" TIMESTAMP(3),
    "attempts" INTEGER NOT NULL DEFAULT 0,
    "bytes" INTEGER NOT NULL DEFAULT 0,
    "requests" INTEGER NOT NULL DEFAULT 0,
    "trace" JSONB NOT NULL DEFAULT '[]',
    "result" JSONB NOT NULL DEFAULT '[]',
    "problem" JSONB,

    CONSTRAINT "IntegrationRun_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "CommercialSnapshot" (
    "id" SERIAL NOT NULL,
    "productId" INTEGER NOT NULL,
    "price" DECIMAL(16,2) NOT NULL,
    "currency" TEXT NOT NULL,
    "quantity" DECIMAL(16,3) NOT NULL,
    "warehouse" TEXT NOT NULL,
    "checkedAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT "CommercialSnapshot_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "CustomerRequest" (
    "id" TEXT NOT NULL,
    "siteId" INTEGER NOT NULL,
    "externalKey" TEXT NOT NULL,
    "fingerprint" TEXT NOT NULL,
    "orderNo" TEXT,
    "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT "CustomerRequest_pkey" PRIMARY KEY ("id")
);

-- CreateIndex
CREATE UNIQUE INDEX "Workspace_ownerId_key" ON "Workspace"("ownerId");

-- CreateIndex
CREATE INDEX "EngineeringSource_nextCheck_idx" ON "EngineeringSource"("nextCheck");

-- CreateIndex
CREATE UNIQUE INDEX "EngineeringSource_siteId_kind_key" ON "EngineeringSource"("siteId", "kind");

-- CreateIndex
CREATE UNIQUE INDEX "ExternalBinding_sourceId_externalKey_key" ON "ExternalBinding"("sourceId", "externalKey");

-- CreateIndex
CREATE UNIQUE INDEX "ExternalBinding_sourceId_productId_key" ON "ExternalBinding"("sourceId", "productId");

-- CreateIndex
CREATE UNIQUE INDEX "Product_siteId_code_key" ON "Product"("siteId", "code");

-- CreateIndex
CREATE UNIQUE INDEX "MappingProfile_sourceId_version_key" ON "MappingProfile"("sourceId", "version");

-- CreateIndex
CREATE UNIQUE INDEX "ReleaseSnapshot_profileId_externalKey_release_iteration_key" ON "ReleaseSnapshot"("profileId", "externalKey", "release", "iteration");

-- CreateIndex
CREATE UNIQUE INDEX "AttributeValue_snapshotId_name_key" ON "AttributeValue"("snapshotId", "name");

-- CreateIndex
CREATE UNIQUE INDEX "AssetVersion_snapshotId_role_key" ON "AssetVersion"("snapshotId", "role");

-- CreateIndex
CREATE INDEX "DerivedAsset_inputHash_profile_idx" ON "DerivedAsset"("inputHash", "profile");

-- CreateIndex
CREATE UNIQUE INDEX "DerivedAsset_assetId_profile_key" ON "DerivedAsset"("assetId", "profile");

-- CreateIndex
CREATE UNIQUE INDEX "ProductRevision_snapshotId_key" ON "ProductRevision"("snapshotId");

-- CreateIndex
CREATE UNIQUE INDEX "ProductRevision_productId_composition_key" ON "ProductRevision"("productId", "composition");

-- CreateIndex
CREATE INDEX "Publication_siteId_supersededAt_idx" ON "Publication"("siteId", "supersededAt");

-- CreateIndex
CREATE UNIQUE INDEX "IntegrationEvent_sourceId_eventKey_key" ON "IntegrationEvent"("sourceId", "eventKey");

-- CreateIndex
CREATE UNIQUE INDEX "IntegrationRun_eventId_key" ON "IntegrationRun"("eventId");

-- CreateIndex
CREATE INDEX "IntegrationRun_state_leaseUntil_idx" ON "IntegrationRun"("state", "leaseUntil");

-- CreateIndex
CREATE INDEX "IntegrationRun_sourceId_createdAt_idx" ON "IntegrationRun"("sourceId", "createdAt");

-- CreateIndex
CREATE INDEX "CommercialSnapshot_productId_checkedAt_idx" ON "CommercialSnapshot"("productId", "checkedAt");

-- CreateIndex
CREATE UNIQUE INDEX "CustomerRequest_siteId_externalKey_key" ON "CustomerRequest"("siteId", "externalKey");

-- AddForeignKey
ALTER TABLE "Workspace" ADD CONSTRAINT "Workspace_ownerId_fkey" FOREIGN KEY ("ownerId") REFERENCES "users"("id") ON DELETE RESTRICT ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "SiteCatalog" ADD CONSTRAINT "SiteCatalog_siteId_fkey" FOREIGN KEY ("siteId") REFERENCES "UsersSites"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "SiteCatalog" ADD CONSTRAINT "SiteCatalog_workspaceId_fkey" FOREIGN KEY ("workspaceId") REFERENCES "Workspace"("id") ON DELETE RESTRICT ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "EngineeringSource" ADD CONSTRAINT "EngineeringSource_siteId_fkey" FOREIGN KEY ("siteId") REFERENCES "SiteCatalog"("siteId") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "ExternalBinding" ADD CONSTRAINT "ExternalBinding_sourceId_fkey" FOREIGN KEY ("sourceId") REFERENCES "EngineeringSource"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "ExternalBinding" ADD CONSTRAINT "ExternalBinding_productId_fkey" FOREIGN KEY ("productId") REFERENCES "Product"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "Product" ADD CONSTRAINT "Product_siteId_fkey" FOREIGN KEY ("siteId") REFERENCES "SiteCatalog"("siteId") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "MappingProfile" ADD CONSTRAINT "MappingProfile_sourceId_fkey" FOREIGN KEY ("sourceId") REFERENCES "EngineeringSource"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "ReleaseSnapshot" ADD CONSTRAINT "ReleaseSnapshot_profileId_fkey" FOREIGN KEY ("profileId") REFERENCES "MappingProfile"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "AttributeValue" ADD CONSTRAINT "AttributeValue_snapshotId_fkey" FOREIGN KEY ("snapshotId") REFERENCES "ReleaseSnapshot"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "AssetVersion" ADD CONSTRAINT "AssetVersion_snapshotId_fkey" FOREIGN KEY ("snapshotId") REFERENCES "ReleaseSnapshot"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "DerivedAsset" ADD CONSTRAINT "DerivedAsset_assetId_fkey" FOREIGN KEY ("assetId") REFERENCES "AssetVersion"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "ProductRevision" ADD CONSTRAINT "ProductRevision_productId_fkey" FOREIGN KEY ("productId") REFERENCES "Product"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "ProductRevision" ADD CONSTRAINT "ProductRevision_snapshotId_fkey" FOREIGN KEY ("snapshotId") REFERENCES "ReleaseSnapshot"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "RevisionFile" ADD CONSTRAINT "RevisionFile_revisionId_fkey" FOREIGN KEY ("revisionId") REFERENCES "ProductRevision"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "RevisionFile" ADD CONSTRAINT "RevisionFile_assetId_fkey" FOREIGN KEY ("assetId") REFERENCES "AssetVersion"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "Publication" ADD CONSTRAINT "Publication_siteId_fkey" FOREIGN KEY ("siteId") REFERENCES "SiteCatalog"("siteId") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "Publication" ADD CONSTRAINT "Publication_productId_fkey" FOREIGN KEY ("productId") REFERENCES "Product"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "Publication" ADD CONSTRAINT "Publication_revisionId_fkey" FOREIGN KEY ("revisionId") REFERENCES "ProductRevision"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "IntegrationEvent" ADD CONSTRAINT "IntegrationEvent_sourceId_fkey" FOREIGN KEY ("sourceId") REFERENCES "EngineeringSource"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "IntegrationRun" ADD CONSTRAINT "IntegrationRun_sourceId_fkey" FOREIGN KEY ("sourceId") REFERENCES "EngineeringSource"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "IntegrationRun" ADD CONSTRAINT "IntegrationRun_eventId_fkey" FOREIGN KEY ("eventId") REFERENCES "IntegrationEvent"("id") ON DELETE SET NULL ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "CommercialSnapshot" ADD CONSTRAINT "CommercialSnapshot_productId_fkey" FOREIGN KEY ("productId") REFERENCES "Product"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "CustomerRequest" ADD CONSTRAINT "CustomerRequest_siteId_fkey" FOREIGN KEY ("siteId") REFERENCES "SiteCatalog"("siteId") ON DELETE CASCADE ON UPDATE CASCADE;
CREATE UNIQUE INDEX "Publication_current" ON "Publication"("siteId", "productId") WHERE "supersededAt" IS NULL;
