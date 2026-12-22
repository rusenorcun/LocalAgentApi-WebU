import { useState } from 'react'
import { useSession } from '../../../hooks/useSession'
import { Segmented } from '../../../components/ui/kit'
import ChatModels from './ChatModels'
import ImageModels from './ImageModels'
import DiskUsage from './DiskUsage'

type Tab = 'chat' | 'image' | 'disk'

export default function ModelsPage() {
  const { can } = useSession()
  const [tab, setTab] = useState<Tab>('chat')
  return (
    <>
      <div className="mb-6">
        <Segmented<Tab>
          tabs
          label="Modeller"
          value={tab}
          onChange={setTab}
          options={[
            { value: 'chat', label: 'Sohbet' },
            ...(can('images') ? [{ value: 'image' as const, label: 'Görsel ve video' }] : []),
            { value: 'disk', label: 'Disk' },
          ]}
        />
      </div>
      {tab === 'chat' && <ChatModels />}
      {tab === 'image' && <ImageModels />}
      {tab === 'disk' && <DiskUsage />}
    </>
  )
}
